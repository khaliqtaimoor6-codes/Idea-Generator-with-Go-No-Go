"""M10 Model Server: POST /score behind /health and /ready.

The fine-tuned scorer (Qwen2.5-1.5B + QLoRA, as a q8_0 GGUF) runs in a llama.cpp server next to this
service; LLAMA_URL points at it. We build the same prompt the model was trained on (src/prompt.py),
then check its JSON answer. Cited ids must come from the evidence we sent; a score with no valid
citation becomes an abstention (score 0, confidence 0).
Its output is validated against the schema; on an invalid response we retry once,
then fall back to the hosted model through M5 /anthropic, marking `model` with
"fallback".  Weights stay out of git (release asset / registry).
"""
from __future__ import annotations

import json
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ValidationError

from contracts import TraceRecord
from src.config import Settings, load_settings
from src.prompt import MAX_EVIDENCE, SYSTEM, build_prompt, load_anchors, parse_answer


class EvidenceIn(BaseModel):
    evidence_id: str
    source: str = ""
    quote: str = ""


class ScoreIn(BaseModel):
    dimension: str
    idea_text: str
    evidence_ids: list[str] = []
    features: dict[str, float] = {}
    profile: dict[str, Any] | None = None  # contracts.Profile as JSON
    evidence: list[EvidenceIn] = []  # quotes the model reads; ids it may cite


class ScoreOut(BaseModel):
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    reason: str = ""
    model: str = ""
    evidence_ids: list[str] = []
    estimated_effort_hours: float | None = None
    risk_blocker: str | None = None
    duplicate_product: str | None = None


def check_citations(raw: dict[str, Any], req: ScoreIn) -> dict[str, Any]:
    """Keep only ids we actually sent. A score with no valid citation is not evidence-backed: abstain."""
    allowed = {e.evidence_id for e in req.evidence} or set(req.evidence_ids)
    cited = [i for i in raw.get("evidence_ids") or [] if i in allowed]
    out = {**raw, "evidence_ids": cited}
    if not cited or float(raw.get("confidence", 0)) == 0:
        out.update(score=0.0, confidence=0.0, evidence_ids=[],
                   reason=raw.get("reason") or "not enough evidence to judge")
    return out


class Scorer(Protocol):
    async def generate(self, req: ScoreIn) -> dict[str, Any]: ...


class StubScorer:
    async def generate(self, req: ScoreIn) -> dict[str, Any]:
        return {"score": 3.0, "confidence": 0.7, "reason": "stub score"}


class LlamaCppScorer:
    """Calls llama.cpp's OpenAI-compatible server (llama-server -m scorer-q8_0.gguf)."""

    def __init__(self, url: str, rubrics: dict[str, str], client: httpx.AsyncClient) -> None:
        self.url, self.rubrics, self.c = url.rstrip("/"), rubrics, client

    async def generate(self, req: ScoreIn) -> dict[str, Any]:
        if req.dimension not in self.rubrics:
            raise ValueError(f"no rubric for {req.dimension}")
        if req.profile is None:
            raise ValueError("profile is required for the fine-tuned scorer")
        evidence = [e.model_dump() for e in req.evidence] or [
            {"evidence_id": i, "source": "", "quote": ""} for i in req.evidence_ids]
        user = build_prompt(req.dimension, self.rubrics[req.dimension], req.idea_text, req.profile, evidence)
        res = await self.c.post(f"{self.url}/v1/chat/completions", json={
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            "temperature": 0, "max_tokens": 220,
        })
        res.raise_for_status()
        return parse_answer(res.json()["choices"][0]["message"]["content"])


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
    elif s.llama_url:
        backend = LlamaCppScorer(s.llama_url, load_anchors(Path(s.rubrics_dir)), client)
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
        if s.hosted_provider == "openai":
            # Any OpenAI-compatible provider (Groq, Gemini, OpenRouter) through M5's passthrough.
            res = await client.post(
                f"{s.tools_url}/openai/chat/completions",
                json={
                    "messages": [{"role": "user", "content": prompt}],
                    "model": s.hosted_model,
                    "temperature": 0,
                    "max_tokens": 200,
                },
            )
            res.raise_for_status()
            choices = res.json().get("choices") or [{}]
            text = (choices[0].get("message") or {}).get("content") or ""
        else:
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
            blocks = res.json().get("content", [])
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
        # Training showed the model the top 5 chunks; serving shows the same, and only those may be cited.
        # With 10, the 1.5B model abstained far more often and calls were twice as slow.
        if len(req.evidence) > MAX_EVIDENCE:
            kept = req.evidence[:MAX_EVIDENCE]
            req = req.model_copy(update={"evidence": kept, "evidence_ids": [e.evidence_id for e in kept]})

        for attempt in range(s.max_retries + 1):
            try:
                raw = await backend.generate(req)
                ScoreOut(**{**raw, "model": ""})  # reject out-of-range output before anything else
                if not s.stub_mode:
                    raw = check_citations(raw, req)
                out = ScoreOut(**{**raw, "model": "stub" if s.stub_mode else s.model_name})
                await t.record("model-server", "llm_call", tool=s.model_name,
                               output=str(raw), retries=attempt)
                return out
            except (ValidationError, ValueError, TypeError, KeyError, httpx.HTTPError) as e:
                await t.record("model-server", "llm_call", tool=s.model_name,
                               error=f"invalid output attempt {attempt}: {type(e).__name__}")

        # fall back to hosted model via M5, with a fallback marker
        if not s.tools_url:
            raise HTTPException(503, "model output invalid and no hosted fallback configured")
        try:
            out = await hosted(req)
        except (httpx.HTTPError, ValueError, KeyError, ValidationError) as e:
            raise HTTPException(503, f"hosted fallback failed: {type(e).__name__}") from e
        await t.record("model-server", "llm_call", tool="hosted",
                       output=str(out.model_dump()), error="fell back after invalid output")
        return out

    return app


app = create_app()
