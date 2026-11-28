"""Pydantic models for every payload exchanged between modules."""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

__all__ = [
    "Dimension", "DIMENSIONS", "Goal", "Profile", "IdeaCard", "EvidenceItem",
    "DimensionScore", "EvidenceSummary", "GateInputs", "VerdictRequest",
    "VerdictLabel", "Stability", "WhatIfChange", "Verdict", "TraceRecord",
]


class Dimension(str, Enum):
    demand_pain = "demand_pain"
    competition = "competition"
    differentiation = "differentiation"
    feasibility = "feasibility"
    risk = "risk"
    learning = "learning"


DIMENSIONS: list[Dimension] = list(Dimension)

Goal = Literal["startup", "portfolio", "course_project"]


class Profile(BaseModel):
    user_id: str
    skills: list[str] = []
    hours_per_week: float = Field(ge=0)
    weeks_available: float = Field(ge=0)
    team_size: int = Field(ge=1)
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Goal
    interests: list[str] = []

    @property
    def available_hours(self) -> float:
        return self.hours_per_week * self.weeks_available * self.team_size


class IdeaCard(BaseModel):
    id: str
    name: str
    summary: str
    problem: str = ""
    customer: str = ""
    niche_tags: list[str] = []
    stage: str = "unknown"
    funding_usd: float | None = None
    source: str
    url: str
    published_at: str | None = None
    fetched_at: str
    text: str = ""


class EvidenceItem(BaseModel):
    evidence_id: str
    card_id: str
    quote: str
    source: str
    url: str
    retrieved_at: str


class DimensionScore(BaseModel):
    dimension: Dimension
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = []
    features: dict[str, float] = {}
    reason: str = ""
    rubric_version: str = ""
    model: str = ""


class EvidenceSummary(BaseModel):
    n_sources: int = Field(ge=0)
    n_platforms: int = Field(ge=0)


class GateInputs(BaseModel):
    estimated_effort_hours: float = Field(ge=0)
    risk_blocker: str | None = None
    duplicate_product: str | None = None


class VerdictRequest(BaseModel):
    idea_id: str
    version: int = 1
    run_id: str
    profile: Profile
    scores: list[DimensionScore]
    evidence: EvidenceSummary
    gates: GateInputs


VerdictLabel = Literal["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]
Stability = Literal["STABLE", "BORDERLINE"]


class WhatIfChange(BaseModel):
    change: str
    dimension: Dimension
    new_score_value: float
    new_score: float
    new_verdict: VerdictLabel


class Verdict(BaseModel):
    idea_id: str
    version: int
    run_id: str
    verdict: VerdictLabel
    stability: Stability
    score: float | None
    confidence: float
    gates: dict[str, Literal["pass", "fail"]]
    reasons: list[str]
    weights: dict[str, float]
    thresholds: dict[str, float]
    scores: list[DimensionScore]
    weakest_dimension: Dimension | None
    what_would_make_go: list[WhatIfChange] = []
    sensitivity: dict[str, object] = {}
    versions: dict[str, str] = {}


class TraceRecord(BaseModel):
    run_id: str
    step_id: int
    parent_step: int | None = None
    agent: str
    kind: Literal["tool_call", "llm_call", "decision"]
    tool: str | None = None
    input: str = ""
    output: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    retries: int = 0
    model: str | None = None
    cache_hit: bool = False
    error: str | None = None
    ts: str
