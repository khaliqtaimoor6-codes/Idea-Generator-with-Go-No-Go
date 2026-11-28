"""Request/response bodies for M2's internal API. Shared payloads come from `contracts`."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from contracts import Goal


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: str
    email: str


class ProfileIn(BaseModel):
    skills: list[str] = []
    interests: list[str] = []
    hours_per_week: float = Field(ge=0, le=100)
    weeks_available: float = Field(ge=0, le=104)
    team_size: int = Field(ge=1, le=10)
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Goal


class ProfileOut(ProfileIn):
    user_id: str
    version: int


class IdeaIn(BaseModel):
    user_id: str
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=10_000)
    source: Literal["own", "generated"] = "own"


class VersionIn(BaseModel):
    text: str = Field(min_length=1, max_length=10_000)
    change: str | None = None


class VersionOut(BaseModel):
    idea_id: str
    version: int
    text: str
    change: str | None
    created_at: datetime


class IdeaOut(BaseModel):
    id: str
    user_id: str
    title: str
    source: str
    created_at: datetime
    latest_version: int
    latest_verdict: str | None = None


class TurnIn(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str = Field(max_length=10_000)


class RunIn(BaseModel):
    run_id: str
    user_id: str
    kind: Literal["discover", "validate"]
    idea_id: str | None = None


class RunUpdate(BaseModel):
    status: Literal["queued", "running", "waiting_user", "done", "failed", "cancelled"] | None = None
    cost: float | None = Field(default=None, ge=0)
    latency: int | None = Field(default=None, ge=0)


class RunOut(RunIn):
    status: str
    cost: float
    latency: int


class ApprovalIn(BaseModel):
    action: str
    estimated_cost: float = Field(ge=0)


class ApprovalDecision(BaseModel):
    decision: Literal["approved", "declined"]


class ApprovalOut(ApprovalIn):
    id: int
    run_id: str
    decision: str


class CacheKeyIn(BaseModel):
    """Everything that can change a verdict must be in the key (Guide section 12)."""
    idea_id: str
    version: int
    profile_version: int
    rubric_version: str
    weights_version: str
