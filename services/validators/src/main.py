"""M9 Validation scorers: POST /score-idea (contract C4).

Four scorers, each owning its dimensions: demand -> demand_pain,
competition -> competition + differentiation, feasibility -> feasibility +
learning, risk -> risk.  Every score combines computed features (numbers from
the evidence / profile) with a model judgement, and cites evidence ids.  A
score with no evidence abstains (score 0, confidence 0).  The model server is
tried first; on failure we fall back to the hosted model through M5, with
`model` containing "fallback".

Runs in STUB_MODE=true returning fixtures so the system boots without a model.
"""
from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import FastAPI

from contracts import (
    Dimension,
    DimensionScore,
    ScoreIdeaRequest,
    ScoreIdeaResponse,
    TraceRecord,
)
from src.config import Settings, load_settings


class NoModelJudgement(Exception):
    """No model produced a real score; the dimension must abstain."""


SCORER_DIMS: dict[str, list[Dimension]] = {
    "demand": [Dimension.demand_pain],
    "competition": [Dimension.competition, Dimension.differentiation],
    "feasibility": [Dimension.feasibility, Dimension.learning],
    "risk": [Dimension.risk],
}


# Which dimension's answer carries each extra field (matches M10's training format).
EXTRA_FIELDS: dict[str, tuple[str, ...]] = {
    "feasibility": ("estimated_effort_hours",),
    "risk": ("risk_blocker",),
    "competition": ("duplicate_product",),
}


def computed_features(scorer: str, req: ScoreIdeaRequest) -> dict[str, float]:
    ev = req.evidence
    feats = {
        "n_sources": float(len({e.card_id for e in ev})),
        "n_platforms": float(len({e.source for e in ev})),
    }
    if scorer == "feasibility":
        feats["available_hours"] = req.profile.available_hours
    return feats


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
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    s = settings or load_settings()
    client = httpx.AsyncClient(timeout=s.request_timeout, transport=transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(title="validators", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, object]:
        return {"status": "ready", "stub_mode": s.stub_mode}

    async def judge(
        req: ScoreIdeaRequest, dim: Dimension, feats: dict[str, float]
    ) -> dict[str, Any]:
        """Return the model's answer for one dimension. Tries M10 then hosted fallback.

        M10 reads the evidence quotes and the student profile, so it can judge them and cite ids."""
        payload = {
            "dimension": dim.value, "idea_text": req.idea_text,
            "evidence_ids": [e.evidence_id for e in req.evidence], "features": feats,
            "profile": req.profile.model_dump(mode="json"),
            "evidence": [{"evidence_id": e.evidence_id, "source": e.source, "quote": e.quote}
                         for e in req.evidence],
        }
        endpoints = []
        if s.model_url:
            endpoints.append((f"{s.model_url}/score", "scorer-lora@v2"))
        if s.tools_url:
            endpoints.append((f"{s.tools_url}/anthropic", f"hosted-fallback({s.hosted_model})"))
        errors = []
        for url, model in endpoints:
            try:
                res = await client.post(url, json=payload)
                res.raise_for_status()
                data = res.json()
                float(data["score"]), float(data["confidence"])  # KeyError/ValueError if malformed
                # Keep the name M10 reports (e.g. the GGUF it serves); mark the hosted path as fallback.
                return {**data, "model": data.get("model") or model if "fallback" not in model else model}
            except (httpx.HTTPError, ValueError, KeyError) as e:
                errors.append(f"{model}: {type(e).__name__}")
        raise NoModelJudgement("; ".join(errors) or "no model configured")

    @app.post("/score-idea", response_model=ScoreIdeaResponse)
    async def score_idea(req: ScoreIdeaRequest) -> ScoreIdeaResponse:
        dims = SCORER_DIMS[req.scorer]
        if s.stub_mode:
            stub_scores = [
                DimensionScore(
                    dimension=d, score=3.0, confidence=0.7,
                    evidence_ids=[req.evidence[0].evidence_id] if req.evidence else [],
                    features={}, reason=f"stub score for {d.value}",
                    rubric_version=f"{d.value}@v1", model="scorer-lora@v1",
                )
                for d in dims
            ]
            return ScoreIdeaResponse(
                scores=stub_scores,
                estimated_effort_hours=100.0 if req.scorer == "feasibility" else None,
                risk_blocker=None,
                duplicate_product="Existing product" if req.scorer == "competition" else None,
                tokens_in=812, tokens_out=140, cost_usd=0.0004, model="scorer-lora@v1",
            )

        t = Tracer(req.run_id, client, s.agentops_url)
        feats = computed_features(req.scorer, req)
        evidence_ids = [e.evidence_id for e in req.evidence]
        scores: list[DimensionScore] = []
        model_used = "scorer-lora@v2"
        extra: dict[str, Any] = {}
        for d in dims:
            if not evidence_ids:
                scores.append(DimensionScore(
                    dimension=d, score=0.0, confidence=0.0,
                    reason="abstained: no evidence ids", rubric_version=f"{d.value}@v2",
                ))
                continue
            try:
                data = await judge(req, d, feats)
            except NoModelJudgement as e:
                # Without a real model judgement this dimension abstains. Never
                # fabricate a 3.0 that would pass every gate.
                scores.append(DimensionScore(
                    dimension=d, score=0.0, confidence=0.0,
                    reason=f"abstained: no model judgement ({str(e)[:150]})",
                    rubric_version=f"{d.value}@v2",
                ))
                await t.record(f"{req.scorer}_scorer", "decision", tool="score",
                               output=f"{d.value}=abstained", error=str(e)[:200])
                continue
            model_used = model = data["model"]
            score, conf = float(data["score"]), float(data["confidence"])
            # Cite what the model cited (M10 drops ids we didn't send). An answer that cites
            # nothing, or has confidence 0, is an abstention.
            cited = [i for i in data.get("evidence_ids", evidence_ids) or [] if i in evidence_ids]
            if not cited or conf == 0:
                score, conf, cited = 0.0, 0.0, []
            scores.append(DimensionScore(
                dimension=d, score=score, confidence=conf, evidence_ids=cited,
                features=feats, reason=str(data.get("reason") or f"model score for {d.value}"),
                rubric_version=f"{d.value}@v2", model=model,
            ))
            await t.record(f"{req.scorer}_scorer", "llm_call", tool="score",
                           output=f"{d.value}={score}", model=model)
            # Extra fields come only from the model's judgement, never from cheap heuristics.
            if cited:
                for key in EXTRA_FIELDS.get(d.value, ()):
                    if data.get(key) not in (None, ""):
                        extra[key] = data[key]

        return ScoreIdeaResponse(scores=scores, model=model_used, **extra)

    return app


app = create_app()
