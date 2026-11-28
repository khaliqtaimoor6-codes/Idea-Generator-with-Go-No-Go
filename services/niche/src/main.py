"""M7 Niche & Trend stub: GET /niches and GET /gaps return fixture data when STUB_MODE=true."""
from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

from src.config import load_settings

app = FastAPI(title="niche-stub")
SETTINGS = load_settings()


class Niche(BaseModel):
    name: str
    trend: str  # rising | flat | saturated
    size: int
    trend_slope: float
    monthly: list[dict[str, object]] = []


class Gap(BaseModel):
    niche: str
    gap: str
    evidence_ids: list[str]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    return {"status": "ready", "stub_mode": SETTINGS.stub_mode}


@app.get("/niches", response_model=list[Niche])
def niches(wish: str = "", goal: str = "portfolio") -> list[Niche]:
    if SETTINGS.stub_mode:
        return [
            Niche(
                name="edtech",
                trend="rising",
                size=140,
                trend_slope=0.31,
                monthly=[{"month": "2026-10", "launches": 12, "mentions": 40}],
            )
        ]
    return []


@app.get("/gaps", response_model=list[Gap])
def gaps(niche: str = "") -> list[Gap]:
    if SETTINGS.stub_mode:
        return [
            Gap(
                niche="edtech",
                gap="No tool matches study partners by timetable",
                evidence_ids=["card_8f21#c2", "card_77a1#c0"],
            )
        ]
    return []
