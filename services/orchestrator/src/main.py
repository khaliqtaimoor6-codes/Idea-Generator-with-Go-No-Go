"""M3 Orchestrator API: start runs, stream progress, answer questions and approve spending."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from contracts import Profile
from src.clients import Deps, HttpTraceSink, http_deps
from src.config import Settings, get_settings
from src.runner import Runner
from src.runtime import RunContext, StdoutSink, TraceSink
from src.workflows import DiscoverInput, DiscoverWorkflow, ValidateInput, ValidateWorkflow


class ValidateIn(BaseModel):
    user_id: str
    idea_id: str
    version: int = 1
    idea_text: str = Field(min_length=1, max_length=10_000)
    profile: Profile
    profile_version: int = 1


class DiscoverIn(BaseModel):
    user_id: str
    profile: Profile
    profile_version: int = 1
    wish: str = Field(default="", max_length=500)
    top_n: int = Field(default=5, ge=1, le=20)


class WhatIfIn(BaseModel):
    """Apply a change; only the steps whose inputs changed are re-run."""
    idea_text: str | None = Field(default=None, min_length=1, max_length=10_000)
    profile: Profile | None = None
    profile_version: int | None = None
    new_version: int


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=2_000)


class ApproveIn(BaseModel):
    approved: bool


def create_app(settings: Settings | None = None, deps: Deps | None = None,
               sinks: list[TraceSink] | None = None) -> FastAPI:
    s = settings or get_settings()
    client = httpx.AsyncClient(timeout=s.timeout_s)
    if sinks is None:
        sinks = [StdoutSink()] + ([HttpTraceSink(s.agentops_url, client)] if s.agentops_url else [])
    runner = Runner(deps or http_deps(s, client), s, sinks)
    inputs: dict[str, tuple[ValidateIn, dict[str, Any]]] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(title="orchestrator", lifespan=lifespan)
    app.state.runner = runner

    def get(run_id: str) -> RunContext:
        ctx = runner.runs.get(run_id)
        if ctx is None:
            raise HTTPException(404, "run not found")
        return ctx

    def start_validate(body: ValidateIn, memo: dict[str, Any] | None = None) -> RunContext:
        ctx = runner.new_context("validate", memo)
        inputs[ctx.run_id] = (body, ctx.memo)
        inp = ValidateInput(**body.model_dump(exclude={"profile"}), profile=body.profile)
        runner.start(ctx, body.user_id, lambda c: ValidateWorkflow(c, runner.deps, s, inp).run(),
                     body.model_dump(mode="json"))
        return ctx

    @app.post("/validate", status_code=202)
    async def validate(body: ValidateIn) -> dict[str, str]:
        return {"run_id": start_validate(body).run_id}

    @app.post("/discover", status_code=202)
    async def discover(body: DiscoverIn) -> dict[str, str]:
        ctx = runner.new_context("discover")
        inp = DiscoverInput(user_id=body.user_id, profile=body.profile,
                            profile_version=body.profile_version, wish=body.wish, top_n=body.top_n)
        runner.start(ctx, body.user_id, lambda c: DiscoverWorkflow(c, runner.deps, s, inp).run(),
                     body.model_dump(mode="json"))
        return {"run_id": ctx.run_id}

    @app.post("/runs/{run_id}/whatif", status_code=202)
    async def whatif(run_id: str, body: WhatIfIn) -> dict[str, str]:
        get(run_id)
        if run_id not in inputs:
            raise HTTPException(409, "what-if is only available for validate runs")
        base, memo = inputs[run_id]
        changes = body.model_dump(exclude={"new_version"}, exclude_none=True)
        if "profile" in changes:
            changes["profile"] = body.profile
        new = base.model_copy(update={**changes, "version": body.new_version})
        return {"run_id": start_validate(new, memo).run_id}

    @app.get("/runs/{run_id}")
    def status(run_id: str) -> dict[str, Any]:
        ctx = get(run_id)
        result = ctx.result.model_dump(mode="json") if hasattr(ctx.result, "model_dump") else ctx.result
        return {"run_id": run_id, "kind": ctx.kind, "state": ctx.state, "pending": ctx.pending,
                "budget": ctx.budget.snapshot(), "result": result, "error": ctx.error}

    @app.get("/runs/{run_id}/events")
    async def events(run_id: str) -> StreamingResponse:
        ctx = get(run_id)

        async def stream() -> AsyncIterator[str]:
            sent = 0
            while True:
                while sent < len(ctx.events):
                    yield f"data: {json.dumps(ctx.events[sent], default=str)}\n\n"
                    sent += 1
                if ctx.state in ("done", "failed", "cancelled", "rejected"):
                    return
                await ctx.wait_event(sent)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/runs/{run_id}/answer")
    def answer(run_id: str, body: AnswerIn) -> dict[str, bool]:
        if not get(run_id).resolve("question", body.text):
            raise HTTPException(409, "run is not waiting for an answer")
        return {"ok": True}

    @app.post("/runs/{run_id}/approve")
    def approve(run_id: str, body: ApproveIn) -> dict[str, bool]:
        if not get(run_id).resolve("approval", body.approved):
            raise HTTPException(409, "run is not waiting for an approval")
        return {"ok": True}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics() -> str:
        runs = list(runner.runs.values())
        by_state: dict[str, int] = {}
        for r in runs:
            by_state[r.state] = by_state.get(r.state, 0) + 1
        lines = ["# TYPE m3_runs gauge"] + [f'm3_runs{{state="{k}"}} {v}' for k, v in by_state.items()]
        lines += ["# TYPE m3_cost_usd_total counter",
                  f"m3_cost_usd_total {sum(r.budget.cost for r in runs):.6f}"]
        return "\n".join(lines) + "\n"

    return app


app = create_app()
