"""Validate and Discover workflows as explicit state machines (Description 3.1 and 3.2).

The orchestrator never decides a verdict: it gathers evidence and scores, then M11 decides.
"""
from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any

from contracts import (
    CheckRequest,
    ClaimCheck,
    Dimension,
    DimensionScore,
    EvidenceItem,
    EvidenceSummary,
    GateInputs,
    Profile,
    ScoreIdeaRequest,
    ScoreIdeaResponse,
    SearchRequest,
    SearchResponse,
    Verdict,
    VerdictRequest,
)
from src.clients import Deps
from src.config import Settings
from src.runtime import Cancelled, RunContext, StepFailed

# Four scorers in parallel; together they cover the six dimensions (decision record #1).
SCORERS: dict[str, list[Dimension]] = {
    "demand": [Dimension.demand_pain],
    "competition": [Dimension.competition, Dimension.differentiation],
    "feasibility": [Dimension.feasibility, Dimension.learning],
    "risk": [Dimension.risk],
}
SCORER_COST_ESTIMATE_USD = 0.001
VERDICT_RANK = {"GO": 0, "PIVOT": 1, "INSUFFICIENT_EVIDENCE": 2, "NO-GO": 3}


class Rejected(Exception):
    """The input rail blocked the request."""


class VState(str, Enum):
    INTAKE = "intake"
    CLARIFY = "clarify"
    EVIDENCE = "evidence"
    SCORING = "scoring"
    VERDICT = "verdict"
    CHALLENGE = "challenge"
    DONE = "done"


@dataclass
class ValidateInput:
    user_id: str
    idea_id: str
    version: int
    idea_text: str
    profile: Profile
    profile_version: int


Handler = Callable[[], Awaitable["VState"]]


class ValidateWorkflow:
    def __init__(self, ctx: RunContext, deps: Deps, s: Settings, inp: ValidateInput,
                 debated: bool = False) -> None:
        self.debated = debated  # Discover already ran the Skeptic on this idea
        self.ctx, self.d, self.s, self.inp = ctx, deps, s, inp
        self.text = inp.idea_text
        self.evidence: list[EvidenceItem] = []
        self.cache_key: dict[str, Any] | None = None
        self.responses: dict[str, ScoreIdeaResponse] = {}
        self.verdict: Verdict | None = None
        self.handlers: dict[VState, Handler] = {
            VState.INTAKE: self.intake, VState.CLARIFY: self.clarify,
            VState.EVIDENCE: self.gather_evidence, VState.SCORING: self.score,
            VState.VERDICT: self.decide, VState.CHALLENGE: self.challenge,
        }

    async def run(self) -> Verdict:
        state = VState.INTAKE
        while state is not VState.DONE:
            nxt = await self.handlers[state]()
            await self.ctx.tracer.record("orchestrator", "decision", input=state.value, output=nxt.value)
            await self.ctx.emit("state", workflow="validate", idea_id=self.inp.idea_id,
                                frm=state.value, to=nxt.value)
            state = nxt
        assert self.verdict is not None
        return self.verdict

    def _call(self, agent: str, tool: str, fn: Callable[[], Awaitable[Any]], payload: Any) -> Awaitable[Any]:
        return self.ctx.call(agent, tool, fn, payload=payload, timeout=self.s.timeout_s,
                             retries=self.s.retries)

    # --- states -----------------------------------------------------------------
    async def intake(self) -> VState:
        rail = await self._call("critic", "rail", lambda: self.d.critic.rail(self.text), self.text)
        if not rail.allowed:
            raise Rejected(rail.reason or "input blocked")
        # Only ask when the answer changes the result: very short ideas retrieve poor evidence.
        return VState.CLARIFY if len(self.text.split()) < self.s.clarify_min_words else VState.EVIDENCE

    async def clarify(self) -> VState:
        answer = await self.ctx.ask("Who is the target user, and what problem does the idea solve for them?")
        rail = await self._call("critic", "rail", lambda: self.d.critic.rail(answer), answer)
        if not rail.allowed:
            raise Rejected(rail.reason or "answer blocked")
        self.text = f"{self.text}\nTarget user and problem: {answer}"
        return VState.EVIDENCE

    async def _from_cache(self) -> bool:
        cache = self.d.cache
        if cache is None or self.debated or self.ctx.memo:  # a what-if already reuses its own steps
            return False
        self.cache_key = await cache.verdict_key(self.text, self.inp.profile, self.inp.profile_version)
        hit = await cache.get_verdict(self.cache_key) if self.cache_key else None
        await self.ctx.emit("cache", kind="verdict", hit=hit is not None)
        if hit is None:
            return False
        ids = {"idea_id": self.inp.idea_id, "version": self.inp.version, "run_id": self.ctx.run_id}
        context = hit.pop("_context")
        self.verdict = Verdict.model_validate({**hit, **ids})
        self.ctx.verdict_request = VerdictRequest.model_validate({**context["request"], **ids})
        self.ctx.accepted, self.ctx.evidence = list(context["accepted"]), dict(context["evidence"])
        await self.ctx.tracer.record("orchestrator", "decision", tool="verdict_cache", output="hit",
                                     cache_hit=True)
        self.cache_key = None  # nothing new to store
        return True

    async def gather_evidence(self) -> VState:
        if await self._from_cache():
            return await self._finish()

        async def fetch() -> list[EvidenceItem]:
            req = SearchRequest(query=self.text, k=10)
            cached = await self.d.cache.get_retrieval(self.text) if self.d.cache else None
            if cached is not None:
                items = cached
                await self.ctx.tracer.record("orchestrator", "tool_call", tool="search_kb", input=req.query,
                                             output=SearchResponse(items=items).model_dump(mode="json"),
                                             cache_hit=True)
            else:
                res = await self._call("orchestrator", "search_kb", lambda: self.d.kb.search(req), req.query)
                self.ctx.budget.charge(cost=res.cost_usd, pages=res.pages_fetched)
                items = list(res.items)
                if self.d.cache and items:
                    await self.d.cache.put_retrieval(self.text, items)
            # Deep search scouts the web for this one idea. With DEEP_SEARCH=always it runs on every Validate:
            # the nightly cards are general, so a specific idea rarely has evidence about it otherwise.
            if self.s.deep_search_always or len({i.card_id for i in items}) < self.s.min_sources:
                ok = await self.ctx.ensure_budget("deep_search", cost=self.s.deep_search_cost_usd,
                                                  pages=self.s.deep_search_pages, required=False)
                if ok:
                    deep = req.model_copy(update={"deep": True})
                    try:
                        more = await self._call("orchestrator", "deep_search",
                                                lambda: self.d.kb.search(deep), deep.query)
                    finally:
                        self.ctx.budget.release(self.s.deep_search_cost_usd, self.s.deep_search_pages)
                    self.ctx.budget.charge(cost=more.cost_usd, pages=more.pages_fetched)
                    # Deep results come first: they are about this idea, and the scorer reads the top 5.
                    seen = {i.evidence_id for i in more.items}
                    items = list(more.items) + [i for i in items if i.evidence_id not in seen]
            return items

        self.evidence = await self.ctx.step("evidence", {"text": self.text}, fetch)
        self.ctx.evidence.update({e.evidence_id: {"source": e.source, "url": e.url, "quote": e.quote}
                                  for e in self.evidence})
        await self.ctx.emit("evidence", count=len(self.evidence))
        return VState.SCORING

    async def score(self) -> VState:
        n = len(SCORERS)
        await self.ctx.ensure_budget("scoring", cost=SCORER_COST_ESTIMATE_USD * n)
        ev_ids = sorted(i.evidence_id for i in self.evidence)
        prof = self.inp.profile.model_dump(mode="json")

        async def one(name: str) -> tuple[str, ScoreIdeaResponse]:
            req = ScoreIdeaRequest(run_id=self.ctx.run_id, scorer=name, idea_text=self.text,  # type: ignore[arg-type]
                                   profile=self.inp.profile, evidence=self.evidence)

            async def run() -> ScoreIdeaResponse:
                try:
                    res: ScoreIdeaResponse = await self._call(
                        f"{name}_scorer", "score", lambda: self.d.scorers.score(req), name)
                except StepFailed as e:  # timeouts / invalid JSON after retries -> abstain
                    return _abstain(name, str(e))
                self.ctx.budget.charge(cost=res.cost_usd, tokens=res.tokens_in + res.tokens_out)
                return _keep_owned(name, res)

            # memo key holds only what this scorer reads, so a profile edit re-runs only feasibility
            key: dict[str, Any] = {"t": self.text, "e": ev_ids}
            if name == "feasibility":
                key["p"] = prof
            return name, await self.ctx.step(f"score:{name}", key, run)

        try:
            self.responses = dict(await asyncio.gather(*(one(name) for name in SCORERS)))
        finally:
            self.ctx.budget.release(SCORER_COST_ESTIMATE_USD * n)
        return VState.VERDICT

    async def decide(self) -> VState:
        feas, risk, comp = (self.responses[k] for k in ("feasibility", "risk", "competition"))
        if feas.estimated_effort_hours is None:
            # Without an effort estimate the feasibility gate cannot be checked; sending 0 hours would
            # make it pass. Treat feasibility as unscored, so M11 answers INSUFFICIENT_EVIDENCE.
            # Only the feasibility dimension depends on the hours; learning keeps its own score.
            kept = [s if s.dimension != Dimension.feasibility else DimensionScore(
                        dimension=s.dimension, score=0.0, confidence=0.0,
                        reason="abstained: no effort estimate") for s in feas.scores]
            self.responses["feasibility"] = feas.model_copy(update={"scores": kept})
            await self.ctx.tracer.record("orchestrator", "decision", input="feasibility",
                                         output="abstained: scorer gave no effort estimate")
        scores = [s for r in self.responses.values() for s in r.scores]
        req = VerdictRequest(
            idea_id=self.inp.idea_id, version=self.inp.version, run_id=self.ctx.run_id,
            profile=self.inp.profile, scores=scores,
            evidence=EvidenceSummary(n_sources=len({e.card_id for e in self.evidence}),
                                     n_platforms=len({e.source for e in self.evidence})),
            gates=GateInputs(
                estimated_effort_hours=(feas.estimated_effort_hours
                                        if feas.estimated_effort_hours is not None else 0.0),
                risk_blocker=risk.risk_blocker, duplicate_product=comp.duplicate_product),
        )
        self.ctx.verdict_request = req
        self.verdict = await self._call("verdict_engine", "verdict", lambda: self.d.verdict.verdict(req),
                                        req.model_dump(mode="json"))
        return VState.CHALLENGE

    async def challenge(self) -> VState:
        """Step 6: the Skeptic objects, the critic checks, M11 lowers the scores (Description 5.3)."""
        assert self.verdict is not None
        if not self.debated and self.verdict.score is not None:
            try:
                await self._skeptic_round()
            except StepFailed as e:  # the verdict stands; the missing challenge is visible in the trace
                await self.ctx.tracer.record("skeptic", "decision", output="challenge skipped",
                                             error=str(e)[:300])
        return await self._finish()

    async def _skeptic_round(self) -> None:
        idea = [{"title": self.inp.idea_id, "text": self.text}]
        objections = await self._call("skeptic", "object", lambda: self.d.ideation.skeptic(
            idea, self.ctx.run_id), {"idea": self.text})
        _charge(self.ctx, objections)
        known = {d.value for d in Dimension}
        objections = [o for o in objections if o.get("dimension") in known]
        if not objections:
            return
        req = CheckRequest(claims=[ClaimCheck(claim=o["claim"], evidence_ids=o.get("evidence_ids", []))
                                   for o in objections])
        checked = await self._call("critic", "check", lambda: self.d.critic.check(req),
                                   req.model_dump(mode="json"))
        accepted = [o["dimension"] for o, ok in zip(objections, checked.supported, strict=True) if ok]
        await self.ctx.emit("challenge", objections=len(objections), accepted=len(accepted))
        if accepted:
            self.verdict = await apply_objections(self.ctx, self.d, self.s, accepted)

    async def _finish(self) -> VState:
        assert self.verdict is not None
        # an abstention may be a temporary outage or a declined search: never remember it
        if self.cache_key and self.d.cache and self.verdict.verdict != "INSUFFICIENT_EVIDENCE":
            await self.d.cache.put_verdict(self.cache_key, self.verdict.model_dump(mode="json"), {
                "request": self.ctx.verdict_request.model_dump(mode="json"),
                "accepted": self.ctx.accepted, "evidence": self.ctx.evidence})
        try:
            await self.d.store.save_verdict(self.verdict, self.inp.profile_version)
        except Exception as e:  # noqa: BLE001 - the verdict is still returned; failure is traced
            await self.ctx.tracer.record("orchestrator", "tool_call", tool="save_verdict", error=str(e)[:300])
        await self.ctx.emit("verdict", idea_id=self.inp.idea_id, verdict=self.verdict.verdict,
                            score=self.verdict.score)
        return VState.DONE


def _charge(ctx: RunContext, out: Any) -> None:
    ctx.budget.charge(cost=getattr(out, "cost_usd", 0.0),
                      tokens=getattr(out, "tokens_in", 0) + getattr(out, "tokens_out", 0))


async def apply_objections(ctx: RunContext, d: Deps, s: Settings, dims: list[str]) -> Verdict:
    """Always recompute from the original scores, so the 1.0 cap per dimension holds over many calls."""
    ctx.accepted += dims
    base, accepted = ctx.verdict_request, list(ctx.accepted)
    payload = {"request": base.model_dump(mode="json"), "accepted_objections": accepted}
    return await ctx.call("verdict_engine", "challenge", lambda: d.verdict.challenge(base, accepted),
                          payload=payload, timeout=s.timeout_s, retries=s.retries)


def _abstain(scorer: str, why: str) -> ScoreIdeaResponse:
    return ScoreIdeaResponse(scores=[DimensionScore(dimension=d, score=0.0, confidence=0.0,
                                                    reason=f"abstained: {why}"[:300])
                                     for d in SCORERS[scorer]])


def _keep_owned(scorer: str, res: ScoreIdeaResponse) -> ScoreIdeaResponse:
    """Accept only this scorer's dimensions; a score without evidence ids becomes an abstention."""
    by_dim = {s.dimension: s for s in res.scores}
    out = []
    for d in SCORERS[scorer]:
        s = by_dim.get(d)
        if s is None or not s.evidence_ids:
            out.append(DimensionScore(dimension=d, score=0.0, confidence=0.0,
                                      reason="abstained: no score with evidence ids"))
        else:
            out.append(s)
    return res.model_copy(update={"scores": out})


# --- Discover -----------------------------------------------------------------------
class DState(str, Enum):
    NICHES = "niches"
    IDEATE = "ideate"
    DEBATE = "debate"
    VALIDATE = "validate"
    RANK = "rank"
    DONE = "done"


@dataclass
class DiscoverInput:
    user_id: str
    profile: Profile
    profile_version: int
    wish: str = ""
    top_n: int = 5


class DiscoverWorkflow:
    def __init__(self, ctx: RunContext, deps: Deps, s: Settings, inp: DiscoverInput) -> None:
        self.ctx, self.d, self.s, self.inp = ctx, deps, s, inp
        self.niches: list[dict[str, Any]] = []
        self.ideas: list[dict[str, Any]] = []
        self.dropped: list[dict[str, Any]] = []
        self.results: list[dict[str, Any]] = []
        self.handlers: dict[DState, Callable[[], Awaitable[DState]]] = {
            DState.NICHES: self.pick_niches, DState.IDEATE: self.ideate, DState.DEBATE: self.debate,
            DState.VALIDATE: self.validate, DState.RANK: self.rank,
        }

    def _call(self, agent: str, tool: str, fn: Callable[[], Awaitable[Any]], payload: Any) -> Awaitable[Any]:
        return self.ctx.call(agent, tool, fn, payload=payload, timeout=self.s.timeout_s,
                             retries=self.s.retries)

    async def run(self) -> dict[str, Any]:
        state = DState.NICHES
        while state is not DState.DONE:
            nxt = await self.handlers[state]()
            await self.ctx.tracer.record("orchestrator", "decision", input=state.value, output=nxt.value)
            await self.ctx.emit("state", workflow="discover", frm=state.value, to=nxt.value)
            state = nxt
        return {"ideas": self.results, "dropped": self.dropped, "niches": self.niches}

    async def pick_niches(self) -> DState:
        p = self.inp.profile
        self.niches = await self._call("niche_analyst", "niches",
                                       lambda: self.d.niches.niches(p, self.inp.wish), self.inp.wish)
        return DState.IDEATE

    async def ideate(self) -> DState:
        ideas = await self._call("ideator", "propose",
                                 lambda: self.d.ideation.propose(self.inp.profile, self.niches,
                                                                 self.ctx.run_id),
                                 {"niches": [n.get("name") for n in self.niches]})
        _charge(self.ctx, ideas)
        for i in ideas:  # every idea must cite its gap evidence
            (self.ideas if i.get("gap_evidence_ids") else self.dropped).append(
                i if i.get("gap_evidence_ids") else {**i, "dropped_because": "no gap evidence"})
        return DState.DEBATE

    async def debate(self) -> DState:
        """Skeptic objects, critic keeps only evidence-backed objections; at most N rounds."""
        for rnd in range(1, self.s.max_debate_rounds + 1):
            if not self.ideas:
                break
            objections = await self._call("skeptic", "object",
                                          lambda: self.d.ideation.skeptic(self.ideas, self.ctx.run_id),
                                          {"round": rnd})
            _charge(self.ctx, objections)
            if not objections:
                break
            req = CheckRequest(claims=[ClaimCheck(claim=o["claim"], evidence_ids=o.get("evidence_ids", []))
                                       for o in objections])
            check = functools.partial(self.d.critic.check, req)
            checked = await self._call("critic", "check", check,
                                       req.model_dump(mode="json"))
            fatal = {o["idea_index"] for o, ok in zip(objections, checked.supported, strict=True)
                     if ok and o.get("fatal", True)}
            await self.ctx.emit("debate", round=rnd, objections=len(objections),
                                accepted=sum(checked.supported), dropped=len(fatal))
            if not fatal:
                break
            self.dropped += [{**self.ideas[i], "dropped_because": "defeated by evidence-backed objection"}
                             for i in sorted(fatal)]
            self.ideas = [x for i, x in enumerate(self.ideas) if i not in fatal]
        return DState.VALIDATE

    async def validate(self) -> DState:
        async def one(idea: dict[str, Any]) -> dict[str, Any]:
            idea_id = await self.d.store.create_idea(self.inp.user_id, idea["title"], idea["text"],
                                                     "generated")
            inp = ValidateInput(user_id=self.inp.user_id, idea_id=idea_id, version=1,
                                idea_text=f"{idea['title']}. {idea['text']}", profile=self.inp.profile,
                                profile_version=self.inp.profile_version)
            child = _child_ctx(self.ctx, idea_id)
            wf = ValidateWorkflow(child, self.d, self.s, inp, debated=True)
            wf.text = inp.idea_text  # generated ideas skip clarification
            wf.handlers[VState.INTAKE] = _skip_clarify(wf)
            try:
                v = await wf.run()
            except (StepFailed, Rejected) as e:
                return {**idea, "idea_id": idea_id, "verdict": None, "error": str(e)[:200]}
            return {**idea, "idea_id": idea_id, "verdict": v.model_dump(mode="json")}

        self.results = list(await asyncio.gather(*(one(i) for i in self.ideas)))
        return DState.RANK

    async def rank(self) -> DState:
        def key(r: dict[str, Any]) -> tuple[int, float]:
            v = r.get("verdict") or {}
            return VERDICT_RANK.get(v.get("verdict", ""), 9), -(v.get("score") or 0.0)

        self.results = sorted(self.results, key=key)[: self.inp.top_n]
        return DState.DONE


def _child_ctx(parent: RunContext, idea_id: str) -> RunContext:
    """Shares budget, tracer and events with the parent; own step memo per idea."""
    child = RunContext(run_id=parent.run_id, kind="validate", budget=parent.budget, tracer=parent.tracer)
    child.events = parent.events
    child.evidence = parent.evidence
    child.budget_lock = parent.budget_lock
    child._new_event = parent._new_event

    async def ask(question: str) -> str:  # never block a Discover run on per-idea questions
        raise Cancelled("clarification not available inside discover")

    child.ask = ask  # type: ignore[method-assign]
    child.approve = parent.approve  # type: ignore[method-assign]
    return child


def _skip_clarify(wf: ValidateWorkflow) -> Handler:
    async def intake() -> VState:
        await wf.intake()
        return VState.EVIDENCE
    return intake
