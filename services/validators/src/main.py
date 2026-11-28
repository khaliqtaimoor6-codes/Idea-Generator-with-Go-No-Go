"""M9 Validation scorers stub: POST /score-idea returns fixture dimension scores when STUB_MODE=true.

One scorer per request (`demand`, `competition`, `feasibility`, `risk`), each owning its
dimensions per CONTRACTS.md C4.
"""
from __future__ import annotations

from fastapi import FastAPI

from contracts import (
    Dimension,
    DimensionScore,
    ScoreIdeaRequest,
    ScoreIdeaResponse,
)
from src.config import load_settings

app = FastAPI(title="validators-stub")
SETTINGS = load_settings()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    return {"status": "ready", "stub_mode": SETTINGS.stub_mode}


@app.post("/score-idea", response_model=ScoreIdeaResponse)
def score_idea(req: ScoreIdeaRequest) -> ScoreIdeaResponse:
    if SETTINGS.stub_mode:
        scores: list[DimensionScore] = []
        for dim in _dims_for_scorer(req.scorer):
            scores.append(
                DimensionScore(
                    dimension=dim,
                    score=3.0,
                    confidence=0.7,
                    evidence_ids=[req.evidence[0].evidence_id] if req.evidence else [],
                    features={},
                    reason=f"stub score for {dim.value}",
                    rubric_version=f"{dim.value}@v1",
                    model="scorer-lora@v1",
                )
            )
        return ScoreIdeaResponse(
            scores=scores,
            estimated_effort_hours=100.0 if req.scorer == "feasibility" else None,
            risk_blocker=None,
            duplicate_product=None if req.scorer != "competition" else "Existing product",
            tokens_in=812,
            tokens_out=140,
            cost_usd=0.0004,
            model="scorer-lora@v1",
        )
    # Real implementation: call the four scorer models in parallel per CONTRACTS.md C4.
    raise NotImplementedError("Scorers not implemented yet")


def _dims_for_scorer(scorer: str) -> list[Dimension]:
    mapping = {
        "demand": [Dimension.demand_pain],
        "competition": [Dimension.competition, Dimension.differentiation],
        "feasibility": [Dimension.feasibility, Dimension.learning],
        "risk": [Dimension.risk],
    }
    return mapping[scorer]
