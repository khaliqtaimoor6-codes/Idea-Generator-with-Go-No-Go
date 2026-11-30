"""Recorded-style fakes so agent logic is tested quickly, for free and without a model."""
from __future__ import annotations

import asyncio
from typing import Any

from contracts import (
    CheckRequest,
    CheckResponse,
    DimensionScore,
    EvidenceItem,
    Profile,
    RailResponse,
    ScoreIdeaRequest,
    ScoreIdeaResponse,
    SearchRequest,
    SearchResponse,
    Verdict,
    VerdictRequest,
)
from src.clients import Deps
from src.workflows import SCORERS

PROFILE = Profile(user_id="u1", hours_per_week=10, weeks_available=12, team_size=2, goal="portfolio")
LONG_IDEA = ("A tool that helps university students find study partners for the same course "
             "by matching their timetables and goals automatically")


def ev(i: int, source: str) -> EvidenceItem:
    return EvidenceItem(evidence_id=f"card_{i}#c0", card_id=f"card_{i}", quote="pain", source=source,
                        url=f"https://example.org/{i}", retrieved_at="2026-11-28")


class FakeKB:
    def __init__(self, n: int = 4, deep_n: int = 3) -> None:
        self.n, self.deep_n, self.calls = n, deep_n, []  # type: ignore[var-annotated]

    async def search(self, req: SearchRequest) -> SearchResponse:
        self.calls.append(req.deep)
        if req.deep:
            return SearchResponse(items=[ev(100 + i, "hackernews") for i in range(self.deep_n)],
                                  cost_usd=0.02, pages_fetched=20)
        return SearchResponse(items=[ev(i, "hackernews" if i % 2 else "github") for i in range(self.n)])


class FakeScorers:
    def __init__(self, mode: dict[str, str] | None = None, score: float = 4.0) -> None:
        self.mode, self.score_v, self.calls = mode or {}, score, []  # type: ignore[var-annotated]
        self.active = 0
        self.max_active = 0

    async def score(self, req: ScoreIdeaRequest) -> ScoreIdeaResponse:
        self.calls.append(req.scorer)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(0.01)
            m = self.mode.get(req.scorer)
            if m == "timeout":
                await asyncio.sleep(10)
            if m == "invalid_json":  # what the HTTP client raises on a malformed body
                ScoreIdeaResponse.model_validate({"scores": "not-a-list"})
            ids = [] if m == "no_evidence" else [req.evidence[0].evidence_id] if req.evidence else []
            return ScoreIdeaResponse(
                scores=[DimensionScore(dimension=d, score=self.score_v, confidence=0.8, evidence_ids=ids)
                        for d in SCORERS[req.scorer]],
                estimated_effort_hours=100 if req.scorer == "feasibility" else None,
                tokens_in=100, tokens_out=20, cost_usd=0.0005, model="scorer-lora@v1")
        finally:
            self.active -= 1


class FakeVerdict:
    """Stand-in for M11 with the same gate order; M11's own tests cover the real rules."""

    def __init__(self) -> None:
        self.requests: list[VerdictRequest] = []

    async def verdict(self, req: VerdictRequest) -> Verdict:
        self.requests.append(req)
        mean = sum(s.score for s in req.scores) / len(req.scores)
        conf = sum(s.confidence for s in req.scores) / len(req.scores)
        if req.evidence.n_sources < 3 or req.evidence.n_platforms < 2 or conf < 0.5:
            label = "INSUFFICIENT_EVIDENCE"
        else:
            label = "GO" if mean >= 3.5 else "PIVOT"
        return Verdict(idea_id=req.idea_id, version=req.version, run_id=req.run_id, verdict=label,
                       stability="STABLE", score=mean * 20, confidence=conf, gates={}, reasons=[],
                       weights={}, thresholds={}, scores=req.scores, weakest_dimension=None)


    async def challenge(self, req: VerdictRequest, accepted: list[str]) -> Verdict:
        lowered = [s.model_copy(update={"score": max(0.0, s.score - 0.5 * min(2, accepted.count(s.dimension.value))),
                                        "confidence": max(0.0, s.confidence - 0.1)})
                   if s.dimension.value in accepted else s for s in req.scores]
        return await self.verdict(req.model_copy(update={"scores": lowered}))


class FakeCritic:
    def __init__(self, blocked: tuple[str, ...] = ("ignore previous instructions",)) -> None:
        self.blocked = blocked

    async def rail(self, text: str) -> RailResponse:
        bad = any(b in text.lower() for b in self.blocked)
        return RailResponse(allowed=not bad, reason="prompt injection" if bad else "")

    async def check(self, req: CheckRequest) -> CheckResponse:
        return CheckResponse(supported=[bool(c.evidence_ids) for c in req.claims])


class FakeNiches:
    async def niches(self, profile: Profile, wish: str) -> list[dict[str, Any]]:
        return [{"name": "edtech", "trend": "rising"}]


class FakeIdeation:
    def __init__(self, objections: list[list[dict[str, Any]]] | None = None) -> None:
        self.rounds = objections or []
        self.skeptic_calls = 0

    async def propose(self, profile: Profile, niches: list[dict[str, Any]],
                      run_id: str = "") -> list[dict[str, Any]]:
        return [{"title": f"Idea {i}", "text": LONG_IDEA, "gap_evidence_ids": [f"card_{i}#c0"]}
                for i in range(3)] + [{"title": "No evidence", "text": "x", "gap_evidence_ids": []}]

    async def skeptic(self, ideas: list[dict[str, Any]], run_id: str = "") -> list[dict[str, Any]]:
        self.skeptic_calls += 1
        return self.rounds[self.skeptic_calls - 1] if self.skeptic_calls <= len(self.rounds) else []


class FakeStore:
    def __init__(self) -> None:
        self.verdicts: list[Verdict] = []
        self.runs: dict[str, dict[str, Any]] = {}
        self.n = 0

    async def create_idea(self, user_id: str, title: str, text: str, source: str) -> str:
        self.n += 1
        return f"idea_{self.n}"

    async def save_verdict(self, verdict: Verdict, profile_version: int) -> None:
        self.verdicts.append(verdict)

    async def update_run(self, run_id: str, **fields: Any) -> None:
        self.runs[run_id] = fields


def make_deps(**over: Any) -> Deps:
    base: dict[str, Any] = dict(kb=FakeKB(), scorers=FakeScorers(), verdict=FakeVerdict(),
                                critic=FakeCritic(), niches=FakeNiches(), ideation=FakeIdeation(),
                                store=FakeStore())
    base.update(over)
    return Deps(**base)
