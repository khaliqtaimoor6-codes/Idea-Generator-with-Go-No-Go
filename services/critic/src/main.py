"""M12 Critic & Guardrails stub: POST /rail (input rail) and POST /check (claim support)
when STUB_MODE=true.
"""
from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

from contracts import CheckRequest, CheckResponse, RailResponse
from src.config import load_settings

app = FastAPI(title="critic-stub")
SETTINGS = load_settings()


class RailIn(BaseModel):
    text: str


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    return {"status": "ready", "stub_mode": SETTINGS.stub_mode}


@app.post("/rail", response_model=RailResponse)
def rail(body: RailIn) -> RailResponse:
    if SETTINGS.stub_mode:
        blocked = "ignore previous instructions" in body.text.lower()
        return RailResponse(
            allowed=not blocked,
            reason="prompt injection" if blocked else "",
        )
    # Real implementation: input-rail injection detection via M12 critic.
    raise NotImplementedError("Input rail not implemented yet")


@app.post("/check", response_model=CheckResponse)
def check(req: CheckRequest) -> CheckResponse:
    if SETTINGS.stub_mode:
        supported = [bool(c.evidence_ids) for c in req.claims]
        notes = [
            "supported by evidence" if ok else "no evidence ids"
            for ok in supported
        ]
        return CheckResponse(supported=supported, notes=notes)
    # Real implementation: verify each claim is supported by its evidence ids.
    raise NotImplementedError("Claim check not implemented yet")
