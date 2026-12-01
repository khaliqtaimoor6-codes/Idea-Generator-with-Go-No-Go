"""M11 HTTP service: POST /verdict, /whatif, /challenge, plus /health and /ready."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from contracts import Dimension, Verdict, VerdictRequest
from src.config import load_config
from src.engine import ENGINE_VERSION, apply_challenges, decide

app = FastAPI(title="verdict-engine")
CONFIG = load_config()


class WhatIfRequest(BaseModel):
    request: VerdictRequest
    dimension: Dimension
    new_score: float = Field(ge=0, le=5)


class ChallengeRequest(BaseModel):
    request: VerdictRequest
    accepted_objections: list[Dimension]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    # the verdict cache keys on this, so old answers do not survive a rule or an engine change
    return {"status": "ready", "config": f"{CONFIG.version}/{ENGINE_VERSION}"}


@app.post("/verdict", response_model=Verdict)
def verdict(req: VerdictRequest) -> Verdict:
    try:
        return decide(req, CONFIG)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/whatif", response_model=Verdict)
def whatif(body: WhatIfRequest) -> Verdict:
    scores = [s.model_copy(update={"score": body.new_score}) if s.dimension == body.dimension
              else s for s in body.request.scores]
    new = body.request.model_copy(update={"scores": scores, "version": body.request.version + 1})
    return verdict(new)


@app.post("/challenge", response_model=Verdict)
def challenge(body: ChallengeRequest) -> Verdict:
    scores = apply_challenges(body.request.scores, body.accepted_objections)
    return verdict(body.request.model_copy(update={"scores": scores}))
