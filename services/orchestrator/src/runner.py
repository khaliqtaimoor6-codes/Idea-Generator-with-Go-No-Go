"""Starts runs as background tasks and keeps their live state."""
from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import Any

from src.clients import Deps
from src.config import Settings
from src.runtime import Budget, Cancelled, RunContext, StepFailed, Tracer, TraceSink
from src.workflows import Rejected


class Runner:
    def __init__(self, deps: Deps, settings: Settings, sinks: list[TraceSink]) -> None:
        self.deps, self.s, self.sinks = deps, settings, sinks
        self.runs: dict[str, RunContext] = {}
        self.tasks: dict[str, asyncio.Task[None]] = {}

    def new_context(self, kind: str, memo: dict[str, Any] | None = None) -> RunContext:
        run_id = f"run_{uuid.uuid4().hex[:10]}"
        ctx = RunContext(run_id=run_id, kind=kind, budget=Budget(self.s.limits),
                         tracer=Tracer(run_id, self.sinks))
        if memo:
            ctx.memo = dict(memo)
        save = getattr(self.deps.store, "record_approval", None)
        if save:
            ctx.on_approval = lambda action, cost, ok: save(run_id, action, cost, ok)
        self.runs[run_id] = ctx
        return ctx

    def start(self, ctx: RunContext, user_id: str, body: Callable[[RunContext], Awaitable[Any]],
              inputs: Any = None) -> None:
        async def go() -> None:
            ctx.state = "running"
            await self._store(ctx.run_id, user_id, ctx.kind)
            # recorded so the replay command can re-run this exact request
            await ctx.tracer.record("orchestrator", "decision", tool="run_input", input=ctx.kind,
                                    output={"request": inputs, "limits": asdict(self.s.limits)})
            await ctx.emit("started", kind=ctx.kind)
            try:
                ctx.result = await body(ctx)
                ctx.state = "done"
            except Cancelled as e:
                ctx.state, ctx.error = "cancelled", str(e)
            except Rejected as e:
                ctx.state, ctx.error = "rejected", str(e)
            except (StepFailed, Exception) as e:  # noqa: BLE001 - a run must always end in a state
                ctx.state, ctx.error = "failed", f"{type(e).__name__}: {e}"[:500]
            await ctx.tracer.record("orchestrator", "decision", input="end", output=ctx.state,
                                    cost_usd=ctx.budget.cost, error=ctx.error)
            await ctx.emit("finished", state=ctx.state, error=ctx.error)
            await self._update(ctx)

        self.tasks[ctx.run_id] = asyncio.create_task(go())

    async def _store(self, run_id: str, user_id: str, kind: str) -> None:
        create = getattr(self.deps.store, "create_run", None)
        if create:
            try:
                await create(run_id, user_id, kind)
            except Exception:  # noqa: BLE001,S110 - M2 being down must not stop the run
                pass

    async def _update(self, ctx: RunContext) -> None:
        status = {"done": "done", "cancelled": "cancelled"}.get(ctx.state, "failed")
        try:
            await self.deps.store.update_run(ctx.run_id, status=status, cost=ctx.budget.cost)
        except Exception:  # noqa: BLE001,S110
            pass

    async def wait(self, run_id: str) -> None:
        await self.tasks[run_id]
