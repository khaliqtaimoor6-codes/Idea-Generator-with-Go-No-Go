"""M10 Model Server: POST /score behind /health and /ready.

The fine-tuned llama.cpp model (or a stub) produces a score for one dimension.
Its output is validated against the schema; on an invalid response we retry once,
then fall back to the hosted model through M5 /anthropic, marking `model` with
"fallback".  Weights stay out of git (release asset / registry).
"""
from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ValidationError

from contracts import TraceRecord
from src.config import Settings, load_settings


class ScoreIn(BaseModel):
    dimension: str
    idea_text: str
    evidence_ids: list[str] = []
    features: dict[str, float] = {}


class ScoreOut(BaseModel):
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    reason: str = ""
    model: str = ""


class Scorer(Protocol):
    async def generate(self, req: ScoreIn) -> dict[str, Any]: ...


class StubScorer:
    async def generate(self, req: ScoreIn) -> dict[str, Any]:
        return {"score": 3.0, "confidence": 0.7, "reason": "stub score"}


class Tracer:
    def __init__(self, run_id: str, client: httpx.AsyncClient, url: str) -> None:
        self.run_id, self.c, self.url, self.step = run_id, client, url.rstrip("/"), 0

    async def record(self, agent: str, kind: str, **kw: Any) -> None:
        self.step += 1
        rec = TraceRecord(
            run_id=self.run_id, step_id=self.step, agent=agent,
            kind=kind,  # type: ignore[arg-type]
            ts=datetime.now(UTC).isoformat(), **kw,
        )
        sys.stdout.write(rec.model_dump_json() + "\n")
        if self.url:
            try:
                await self.c.post(f"{self.url}/trace", json=rec.model_dump(mode="json"))
            except httpx.HTTPError:
                pass


def create_app(
    settings: Settings | None = None,
    scorer: Scorer | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    s = settings or load_settings()
    client = httpx.AsyncClient(timeout=s.request_timeout, transport=transport)
    # In real mode a real scorer must be injected; the stub is only for STUB_MODE.
    if scorer is not None:
        backend: Scorer | None = scorer
    elif s.stub_mode:
        backend = StubScorer()
    else:
        backend = None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(title="model-server", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, object]:
        return {"status": "ready", "stub_mode": s.stub_mode}

    async def hosted(req: ScoreIn) -> ScoreOut:
        prompt = (
            f"Score the idea for {req.dimension} on 0-5. Idea: {req.idea_text}. "
            f"Evidence ids: {req.evidence_ids}. Features: {req.features}. "
            "Return JSON with score, confidence and reason."
        )
        # M5 #18 forwards raw Anthropic SDK requests at /anthropic/v1/messages
        # and returns the raw response unchanged.
        res = await client.post(
            f"{s.tools_url}/anthropic/v1/messages",
            headers={"anthropic-version": "2023-06-01"},
            json={
                "messages": [{"role": "user", "content": prompt}],
                "model": s.hosted_model,
                "max_tokens": 200,
            },
        )
        res.raise_for_status()
        data = res.json()
        import json
        blocks = data.get("content", [])
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        parsed = json.loads(text) if text else {}
        return ScoreOut(
            score=float(parsed["score"]),
            confidence=float(parsed.get("confidence", 0.5)),
            reason=str(parsed.get("reason", "hosted model")),
            model=f"hosted-fallback({s.hosted_model})",
        )

    @app.post("/score", response_model=ScoreOut)
    async def score(req: ScoreIn) -> ScoreOut:
        if backend is None:
            # No real model loaded: refuse to score. M9 will abstain, never a fake 3.0.
            raise HTTPException(503, "no scorer model loaded")
        t = Tracer("model-score", client, "")

        for attempt in range(s.max_retries + 1):
            try:
                raw = await backend.generate(req)
                out = ScoreOut(**raw, model="stub" if s.stub_mode else s.model_name)
                await t.record("model-server", "llm_call", tool=s.model_name,
                               output=str(raw), retries=attempt)
                return out
            except (ValidationError, ValueError, TypeError) as e:
                await t.record("model-server", "llm_call", tool=s.model_name,
                               error=f"invalid output attempt {attempt}: {type(e).__name__}")

        # fall back to hosted model via M5, with a fallback marker
        out = await hosted(req)
        await t.record("model-server", "llm_call", tool="hosted",
                       output=str(out.model_dump()), error="fell back after invalid output")
        return out

    return app


app = create_app()
