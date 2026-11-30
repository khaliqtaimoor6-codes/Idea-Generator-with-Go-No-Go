"""Run context: budget, tracing, live events, user questions/approvals, retries and step memo."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, TypeVar

from contracts import TraceRecord
from src.config import Limits

log = logging.getLogger("orchestrator")
T = TypeVar("T")


class Cancelled(Exception):
    """The user declined an approval or the run was stopped."""


class StepFailed(Exception):
    pass


# --- tracing ------------------------------------------------------------------
class TraceSink(Protocol):
    async def write(self, rec: TraceRecord) -> None: ...


class StdoutSink:
    async def write(self, rec: TraceRecord) -> None:
        sys.stdout.write(rec.model_dump_json() + "\n")


class MemorySink:
    def __init__(self) -> None:
        self.records: list[TraceRecord] = []

    async def write(self, rec: TraceRecord) -> None:
        self.records.append(rec)


class Tracer:
    def __init__(self, run_id: str, sinks: list[TraceSink]) -> None:
        self.run_id, self.sinks, self._step = run_id, sinks, 0

    async def record(self, agent: str, kind: str, *, tool: str | None = None, input: Any = "",
                     output: Any = "", parent: int | None = None, **extra: Any) -> int:
        self._step += 1
        rec = TraceRecord(run_id=self.run_id, step_id=self._step, parent_step=parent, agent=agent,
                          kind=kind, tool=tool, input=_short(input, 100_000), output=_short(output, 100_000),  # type: ignore[arg-type]
                          ts=datetime.now(UTC).isoformat(), **extra)
        for s in self.sinks:
            try:
                await s.write(rec)
            except Exception as e:  # noqa: BLE001 - tracing must never break a run
                log.warning("trace sink failed: %s", e)
        return self._step


def _short(x: Any, n: int = 2000) -> str:
    s = x if isinstance(x, str) else json.dumps(x, default=str)
    return s[:n]


# --- budget -------------------------------------------------------------------
@dataclass
class Budget:
    limits: Limits
    cost: float = 0.0
    steps: int = 0
    tokens: int = 0
    pages: int = 0
    extra_cost: float = 0.0  # raised by user approvals
    extra_pages: int = 0
    reserved_cost: float = 0.0  # allowed but not charged yet (parallel ideas)
    reserved_pages: int = 0

    def over(self, cost: float = 0.0, pages: int = 0, tokens: int = 0) -> str | None:
        if self.cost + self.reserved_cost + cost > self.limits.max_cost_usd + self.extra_cost + 1e-12:
            return "cost"
        if self.pages + self.reserved_pages + pages > self.limits.max_pages + self.extra_pages:
            return "pages"
        if self.tokens + tokens > self.limits.max_tokens:
            return "tokens"
        if self.steps + 1 > self.limits.max_steps:
            return "steps"
        return None

    def charge(self, cost: float = 0.0, pages: int = 0, tokens: int = 0) -> None:
        self.cost += cost
        self.pages += pages
        self.tokens += tokens
        self.steps += 1

    def reserve(self, cost: float, pages: int) -> None:
        self.reserved_cost += cost
        self.reserved_pages += pages

    def release(self, cost: float, pages: int = 0) -> None:
        self.reserved_cost = max(0.0, self.reserved_cost - cost)
        self.reserved_pages = max(0, self.reserved_pages - pages)

    def snapshot(self) -> dict[str, float]:
        return {"cost_usd": round(self.cost, 6), "steps": self.steps, "tokens": self.tokens,
                "pages": self.pages,
                "max_cost_usd": self.limits.max_cost_usd + self.extra_cost}


# --- run context --------------------------------------------------------------
@dataclass
class RunContext:
    run_id: str
    kind: str
    budget: Budget
    tracer: Tracer
    state: str = "queued"
    events: list[dict[str, Any]] = field(default_factory=list)
    memo: dict[str, tuple[str, Any]] = field(default_factory=dict)
    pending: dict[str, Any] | None = None
    result: Any = None
    verdict_request: Any = None  # the original VerdictRequest; challenges always start from it
    accepted: list[str] = field(default_factory=list)  # dimensions of accepted objections
    evidence: dict[str, dict[str, str]] = field(default_factory=dict)  # id -> source, url, quote
    on_approval: Callable[[str, float, bool], Awaitable[None]] | None = None
    budget_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    error: str | None = None
    _waiter: asyncio.Future[Any] | None = None
    _new_event: asyncio.Condition = field(default_factory=asyncio.Condition)

    async def emit(self, type_: str, **data: Any) -> None:
        self.events.append({"seq": len(self.events), "type": type_, **data,
                            "budget": self.budget.snapshot()})
        async with self._new_event:
            self._new_event.notify_all()

    async def wait_event(self, after: int, timeout: float = 15.0) -> None:
        async with self._new_event:
            if len(self.events) > after:
                return
            try:
                await asyncio.wait_for(self._new_event.wait(), timeout)
            except TimeoutError:
                pass

    async def _wait_user(self, pending: dict[str, Any]) -> Any:
        self.pending, self.state = pending, "waiting_user"
        self._waiter = asyncio.get_running_loop().create_future()
        await self.emit("waiting_user", **pending)
        try:
            return await self._waiter
        finally:
            self.pending, self._waiter, self.state = None, None, "running"

    def resolve(self, kind: str, value: Any) -> bool:
        if not self.pending or self.pending["kind"] != kind or not self._waiter or self._waiter.done():
            return False
        self._waiter.set_result(value)
        return True

    async def ask(self, question: str) -> str:
        await self.tracer.record("orchestrator", "decision", input=question, output="ask_user")
        answer = str(await self._wait_user({"kind": "question", "question": question}))
        await self.tracer.record("user", "decision", tool="answer", input=question, output=answer)
        return answer

    async def approve(self, action: str, cost: float, pages: int = 0) -> bool:
        """Stop at budget and ask. Approval raises the limit by exactly this step's cost."""
        ok = bool(await self._wait_user({"kind": "approval", "action": action,
                                         "estimated_cost_usd": cost, "pages": pages}))
        await self.tracer.record("user", "decision", tool="approval", input=action,
                                 output="approved" if ok else "declined")
        if self.on_approval:
            try:
                await self.on_approval(action, cost, ok)
            except Exception as e:  # noqa: BLE001 - the decision still holds; it is in the trace too
                log.warning("could not save the approval: %s", e)
        if ok:
            b = self.budget
            b.extra_cost += max(0.0, b.cost + b.reserved_cost + cost - b.limits.max_cost_usd - b.extra_cost)
            b.extra_pages += max(0, b.pages + b.reserved_pages + pages - b.limits.max_pages - b.extra_pages)
        return ok

    async def ensure_budget(self, action: str, cost: float = 0.0, pages: int = 0,
                            tokens: int = 0, required: bool = True) -> bool:
        """Check, ask if needed, then reserve. One at a time: ideas validated in parallel share one
        budget and one prompt. The caller must `release` what it reserved."""
        async with self.budget_lock:
            ok = await self._ensure(action, cost, pages, tokens, required)
            if ok:
                self.budget.reserve(cost, pages)
            return ok

    async def _ensure(self, action: str, cost: float, pages: int, tokens: int, required: bool) -> bool:
        reason = self.budget.over(cost, pages, tokens)
        if reason is None:
            return True
        await self.emit("budget", reason=reason, action=action)
        if reason in ("steps", "tokens"):  # hard caps: never extended
            raise Cancelled(f"budget exhausted ({reason})")
        ok = await self.approve(action, cost, pages)
        if not ok and required:
            raise Cancelled(f"user declined: {action}")
        return ok

    async def step(self, name: str, inputs: Any, fn: Callable[[], Awaitable[T]]) -> T:
        """Run `fn` unless the same step already ran with identical inputs (re-run only what changed)."""
        h = hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()
        if name in self.memo and self.memo[name][0] == h:
            await self.tracer.record("orchestrator", "decision", input=name, output="reused",
                                     cache_hit=True)
            await self.emit("step", name=name, status="reused")
            return self.memo[name][1]  # type: ignore[no-any-return]
        await self.emit("step", name=name, status="started")
        out = await fn()
        self.memo[name] = (h, out)
        await self.emit("step", name=name, status="done")
        return out

    async def call(self, agent: str, tool: str, fn: Callable[[], Awaitable[T]], *, payload: Any,
                   timeout: float, retries: int) -> T:
        """Timeout + retry with back-off; every attempt is traced."""
        last: Exception | None = None
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            await self.emit("tool_call", agent=agent, tool=tool, attempt=attempt)
            try:
                out = await asyncio.wait_for(fn(), timeout)
            except Exception as e:  # noqa: BLE001 - classified below, retried, then re-raised
                last = e
                await self.tracer.record(agent, "tool_call", tool=tool, input=payload, retries=attempt,
                                         latency_ms=int((time.perf_counter() - t0) * 1000),
                                         error=f"{type(e).__name__}: {e}"[:300])
                if attempt < retries:
                    await asyncio.sleep(min(2.0, 0.05 * 2**attempt))
                continue
            usage = {k: getattr(out, k) for k in ("tokens_in", "tokens_out", "cost_usd")
                     if hasattr(out, k)}
            shown = out.model_dump(mode="json") if hasattr(out, "model_dump") else out
            await self.tracer.record(agent, "tool_call", tool=tool, input=payload, retries=attempt,
                                     output=shown,
                                     latency_ms=int((time.perf_counter() - t0) * 1000),
                                     model=getattr(out, "model", None) or None, **usage)
            return out
        raise StepFailed(f"{agent}.{tool} failed after {retries + 1} attempts: {last}")
