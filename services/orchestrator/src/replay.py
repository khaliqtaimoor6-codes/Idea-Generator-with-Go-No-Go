"""Replay a stored Validate run using the tool results recorded in its trace (Guide section 7).

    python -m src.replay RUN_ID --agentops http://agentops:8000

No module is called and no money is spent: every tool result, user answer and approval comes
from the trace. If the replayed verdict differs, the agent logic changed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import defaultdict, deque
from typing import Any

import httpx
from pydantic import BaseModel

from contracts import (
    CheckRequest,
    CheckResponse,
    Profile,
    RailResponse,
    ScoreIdeaRequest,
    ScoreIdeaResponse,
    SearchRequest,
    SearchResponse,
    TraceRecord,
    Verdict,
    VerdictRequest,
)
from src.clients import Deps
from src.config import Limits, Settings
from src.runtime import Budget, MemorySink, RunContext, Tracer
from src.workflows import ValidateInput, ValidateWorkflow


class RecordedFailure(Exception):
    pass


class Tape:
    """Successful tool outputs per (agent, tool), in recorded order."""

    def __init__(self, records: list[TraceRecord]) -> None:
        self.q: dict[tuple[str, str], deque[str]] = defaultdict(deque)
        self.answers: deque[str] = deque()
        self.approvals: deque[bool] = deque()
        self.inputs: dict[str, Any] | None = None
        self.limits: dict[str, Any] | None = None
        self.original: str | None = None
        self.requests: dict[str, deque[Any]] = defaultdict(deque)
        self.differences: list[str] = []
        for r in sorted(records, key=lambda r: r.step_id):
            if r.kind == "decision" and r.tool == "verdict_cache":
                raise ValueError("run was answered from the verdict cache; replay the run that filled it")
            if r.agent == "orchestrator" and r.kind == "decision" and r.input == "end":
                break  # later records are the user's challenges, not part of the run
            if r.kind == "tool_call" and not r.error:
                self.q[(r.agent, r.tool or "")].append(r.output)
                if r.agent == "verdict_engine":
                    self.requests[r.tool or ""].append(json.loads(r.input))
                    self.original = json.loads(r.output).get("verdict")
            elif r.kind == "decision" and r.tool == "run_input" and r.input == "validate":
                recorded = json.loads(r.output)
                self.inputs, self.limits = recorded["request"], recorded["limits"]
            elif r.kind == "decision" and r.tool == "answer":
                self.answers.append(r.output)
            elif r.kind == "decision" and r.tool == "approval":
                self.approvals.append(r.output == "approved")

    @staticmethod
    def _decision_inputs(x: Any) -> Any:
        """M11 never reads `reason`, and an abstention's reason holds error text that varies."""
        if isinstance(x, dict):
            return {k: Tape._decision_inputs(v) for k, v in x.items() if k != "reason"}
        return [Tape._decision_inputs(v) for v in x] if isinstance(x, list) else x

    def compare(self, tool: str, got: Any) -> None:
        """M11 is deterministic: same request, same verdict. So compare what the agents send it."""
        want = self.requests[tool].popleft() if self.requests[tool] else None
        if self._decision_inputs(want) != self._decision_inputs(got):
            self.differences.append(f"{tool} request differs from the recorded one")

    def take(self, agent: str, tool: str, model: type[BaseModel]) -> Any:
        q = self.q.get((agent, tool))
        if not q:  # the original call failed every attempt: fail the same way
            raise RecordedFailure(f"no recorded result for {agent}.{tool}")
        return model.model_validate_json(q.popleft())


def _dump(m: BaseModel) -> Any:
    return m.model_dump(mode="json")


def tape_deps(t: Tape) -> Deps:
    class KB:
        async def search(self, req: SearchRequest) -> SearchResponse:
            return t.take("orchestrator", "deep_search" if req.deep else "search_kb",  # type: ignore[no-any-return]
                          SearchResponse)

    class Scorers:
        async def score(self, req: ScoreIdeaRequest) -> ScoreIdeaResponse:
            return t.take(f"{req.scorer}_scorer", "score", ScoreIdeaResponse)  # type: ignore[no-any-return]

    class Engine:
        async def verdict(self, req: VerdictRequest) -> Verdict:
            t.compare("verdict", _dump(req))
            return t.take("verdict_engine", "verdict", Verdict)  # type: ignore[no-any-return]

        async def challenge(self, req: VerdictRequest, accepted: list[str]) -> Verdict:
            t.compare("challenge", {"request": _dump(req), "accepted_objections": accepted})
            return t.take("verdict_engine", "challenge", Verdict)  # type: ignore[no-any-return]

    class Critic:
        async def rail(self, text: str) -> RailResponse:
            return t.take("critic", "rail", RailResponse)  # type: ignore[no-any-return]

        async def check(self, req: CheckRequest) -> CheckResponse:
            return t.take("critic", "check", CheckResponse)  # type: ignore[no-any-return]

    class Unused:
        async def niches(self, *a: Any) -> list[dict[str, Any]]:
            raise RecordedFailure("discover replay is not supported")

        async def propose(self, *a: Any) -> list[dict[str, Any]]:
            raise RecordedFailure("discover replay is not supported")

        async def skeptic(self, *a: Any) -> list[dict[str, Any]]:
            q = t.q.get(("skeptic", "object"))
            if not q:
                raise RecordedFailure("no recorded result for skeptic.object")
            return list(json.loads(q.popleft()))

        async def create_idea(self, *a: Any) -> str:
            return "replay"

        async def save_verdict(self, *a: Any) -> None:  # replay never writes
            return None

        async def update_run(self, *a: Any, **k: Any) -> None:
            return None

    u = Unused()
    return Deps(kb=KB(), scorers=Scorers(), verdict=Engine(), critic=Critic(), niches=u,
                ideation=u, store=u)


async def replay(records: list[TraceRecord], settings: Settings | None = None) -> dict[str, Any]:
    t = Tape(records)
    if t.inputs is None:
        raise ValueError("trace has no validate run_input record; only validate runs can be replayed")
    s = settings or Settings(timeout_s=5, retries=0)
    limits = Limits(**t.limits) if t.limits else Limits()  # same limits -> same approval points
    sink = MemorySink()
    run_id = records[0].run_id
    ctx = RunContext(run_id, "validate", Budget(limits), Tracer(run_id, [sink]))

    async def ask(question: str) -> str:
        return t.answers.popleft() if t.answers else ""

    async def approve(action: str, cost: float, pages: int = 0) -> bool:
        return t.approvals.popleft() if t.approvals else False

    ctx.ask = ask  # type: ignore[method-assign]
    ctx.approve = approve  # type: ignore[method-assign]
    i = t.inputs
    inp = ValidateInput(user_id=i["user_id"], idea_id=i["idea_id"], version=i["version"],
                        idea_text=i["idea_text"], profile=Profile.model_validate(i["profile"]),
                        profile_version=i["profile_version"])
    v = await ValidateWorkflow(ctx, tape_deps(t), s, inp).run()
    return {"run_id": run_id, "original_verdict": t.original, "replayed_verdict": v.verdict,
            "same": v.verdict == t.original and not t.differences,
            "differences": t.differences, "replayed_steps": len(sink.records)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Replay a stored run from its trace")
    ap.add_argument("run_id")
    ap.add_argument("--agentops", required=True, help="M13 base URL")
    a = ap.parse_args(argv)
    r = httpx.get(f"{a.agentops.rstrip('/')}/runs/{a.run_id}/trace", timeout=30)
    r.raise_for_status()
    out = asyncio.run(replay([TraceRecord.model_validate(x) for x in r.json()]))
    print(json.dumps(out, indent=2))
    return 0 if out["same"] else 1


if __name__ == "__main__":
    sys.exit(main())
