"""M8 Idea Generator agents: POST /propose (Gap Analyst + Ideator) and POST /skeptic.

Called by M3's Discover workflow, which runs the debate loop (max 3 rounds) and sends the
Skeptic's objections to M12 before dropping any idea.
"""

from __future__ import annotations

import json
import sys
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from contracts import Profile, SearchRequest, SearchResponse, TraceRecord
from src.agents import GapAnalyst, Ideator, Skeptic, stub_ideas
from src.config import Settings, get_settings
from src.llm import LLM, ClaudeLLM, LLMError, Usage, load_prompt


class ProposeIn(BaseModel):
    profile: Profile
    niches: list[dict[str, Any]] = Field(max_length=10)
    run_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_\-]{1,64}$")


class SkepticIn(BaseModel):
    ideas: list[dict[str, Any]] = Field(max_length=20)
    run_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_\-]{1,64}$")


class HttpKB:
    def __init__(self, base: str, c: httpx.AsyncClient) -> None:
        self.base, self.c = base.rstrip("/"), c

    async def search(self, req: SearchRequest) -> SearchResponse:
        r = await self.c.post(f"{self.base}/search", json=req.model_dump(mode="json"))
        r.raise_for_status()
        return SearchResponse.model_validate(r.json())


class HttpNiche:
    def __init__(self, base: str, c: httpx.AsyncClient) -> None:
        self.base, self.c = base.rstrip("/"), c

    async def gaps(self, niche: str) -> list[dict[str, Any]]:
        r = await self.c.get(f"{self.base}/gaps", params={"niche": niche})
        r.raise_for_status()
        return [g for g in r.json() if g.get("gap")]


class Tracer:
    """One trace record per agent step: stdout always, M13 best-effort."""

    def __init__(self, run_id: str, c: httpx.AsyncClient, agentops_url: str) -> None:
        self.run_id, self.c, self.url, self.step = run_id, c, agentops_url.rstrip("/"), 0

    async def record(self, agent: str, kind: str, **kw: Any) -> None:
        self.step += 1
        rec = TraceRecord(
            run_id=self.run_id,
            step_id=self.step,
            agent=agent,
            kind=kind,  # type: ignore[arg-type]
            ts=datetime.now(UTC).isoformat(),
            **kw,
        )
        sys.stdout.write(rec.model_dump_json() + "\n")
        if self.url:
            try:
                await self.c.post(f"{self.url}/trace", json=rec.model_dump(mode="json"))
            except httpx.HTTPError:
                pass


def _usage(u: Usage | None) -> dict[str, Any]:
    return (
        {}
        if u is None
        else {
            "tokens_in": u.tokens_in,
            "tokens_out": u.tokens_out,
            "latency_ms": u.latency_ms,
            "model": u.model,
        }
    )


def create_app(
    settings: Settings | None = None,
    llm: LLM | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    s = settings or get_settings()
    client = httpx.AsyncClient(timeout=30, transport=transport)
    kb, niche = HttpKB(s.kb_url, client), HttpNiche(s.niche_url, client)
    model: LLM | None = llm if llm is not None else (None if s.stub_mode else ClaudeLLM(s.model, s.timeout_s))
    ideator_prompt, skeptic_prompt = (
        load_prompt(s.prompts_dir, "ideator"),
        load_prompt(s.prompts_dir, "skeptic"),
    )
    analyst = GapAnalyst(niche, kb, s.evidence_per_gap, s.max_niches)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(title="ideation", lifespan=lifespan)

    def tracer(run_id: str | None) -> Tracer:
        return Tracer(run_id or f"ideation_{uuid.uuid4().hex[:10]}", client, s.agentops_url)

    @app.post("/propose")
    async def propose(body: ProposeIn) -> list[dict[str, Any]]:
        t = tracer(body.run_id)
        try:
            gaps, evidence = await analyst.run(body.niches)
        except httpx.HTTPError as e:
            raise HTTPException(
                502, f"knowledge base or niche service unavailable: {type(e).__name__}"
            ) from e
        await t.record(
            "gap_analyst",
            "tool_call",
            tool="gaps+search",
            input=json.dumps(body.niches)[:2000],
            output=json.dumps({"gaps": len(gaps), "evidence": len(evidence)}),
        )
        if not gaps:
            return []
        if model is None:
            ideas = stub_ideas(gaps, s.max_ideas)
            await t.record("ideator", "decision", output=f"stub: {len(ideas)} ideas")
            return ideas
        try:
            ideas, usage, removed = await Ideator(model, ideator_prompt, s.max_ideas).run(
                body.profile, gaps, evidence
            )
        except LLMError as e:
            await t.record("ideator", "llm_call", error=str(e))
            raise HTTPException(502, str(e)) from e
        await t.record(
            "ideator",
            "llm_call",
            tool="propose",
            output=json.dumps(ideas)[:20000],
            **_usage(usage),
            error=f"removed {removed} invented evidence ids" if removed else None,
        )
        return ideas

    @app.post("/skeptic")
    async def skeptic(body: SkepticIn) -> list[dict[str, Any]]:
        if model is None:
            return []  # stub: no objections
        t = tracer(body.run_id)
        try:
            objections, usage, discarded = await Skeptic(model, skeptic_prompt, kb, s.evidence_per_idea).run(
                body.ideas
            )
        except httpx.HTTPError as e:
            raise HTTPException(502, f"knowledge base unavailable: {type(e).__name__}") from e
        except LLMError as e:
            await t.record("skeptic", "llm_call", error=str(e))
            raise HTTPException(502, str(e)) from e
        await t.record(
            "skeptic",
            "llm_call",
            tool="object",
            output=json.dumps(objections)[:20000],
            **_usage(usage),
            error=f"discarded {discarded} objections without evidence" if discarded else None,
        )
        return objections

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, Any]:
        return {
            "status": "ready",
            "stub_mode": model is None,
            "prompts": [ideator_prompt[0], skeptic_prompt[0]],
        }

    return app
