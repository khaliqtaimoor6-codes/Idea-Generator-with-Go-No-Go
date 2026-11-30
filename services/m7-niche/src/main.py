"""M7 Niche & Trend Analyst stub.

GET /niches  -> cluster cards into named niches with trend labels
GET  /gaps   -> list gaps with evidence ids

Runs in STUB_MODE=true returning fixtures so Taimoor's orchestrator is never
blocked; full real implementation clusters M6i cards into niches and builds
monthly time series.
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from src.config import load_settings

app = FastAPI(title="m7-niche")
SETTINGS = load_settings()


FIXTURE_NICHES: list[dict[str, Any]] = [
    {
        "name": "edtech",
        "trend": "rising",
        "size": 140,
        "trend_slope": 0.31,
        "monthly": [{"month": "2026-10", "launches": 12, "mentions": 40}],
    },
    {
        "name": "devtools",
        "trend": "flat",
        "size": 210,
        "trend_slope": 0.02,
        "monthly": [{"month": "2026-10", "launches": 8, "mentions": 35}],
    },
    {
        "name": "ai-infra",
        "trend": "saturated",
        "size": 890,
        "trend_slope": -0.05,
        "monthly": [{"month": "2026-10", "launches": 45, "mentions": 200}],
    },
]

FIXTURE_GAPS: list[dict[str, Any]] = [
    {
        "niche": "edtech",
        "gap": "No tool matches study partners by timetable",
        "evidence_ids": ["card_8f21#c2", "card_77a1#c0"],
    },
    {
        "niche": "devtools",
        "gap": "No local-first SQL IDE for SQLite",
        "evidence_ids": ["card_33b4#c1"],
    },
]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    return {"status": "ready", "stub_mode": SETTINGS.stub_mode}


@app.get("/niches")
def niches(wish: str = "", goal: str = "portfolio") -> list[dict[str, Any]]:
    if SETTINGS.stub_mode:
        result = FIXTURE_NICHES
        if wish:
            result = [n for n in result if wish.lower() in n["name"].lower()]
        return result
    # Real implementation: cluster M6i cards into niches, build monthly series.
    raise NotImplementedError("Niche clustering not implemented yet")


@app.get("/gaps")
def gaps(niche: str = "") -> list[dict[str, Any]]:
    if SETTINGS.stub_mode:
        result = FIXTURE_GAPS
        if niche:
            result = [g for g in result if g["niche"] == niche]
        return result
    # Real implementation: list gaps with evidence ids.
    raise NotImplementedError("Gaps listing not implemented yet")


@app.get("/trend/{niche}")
def trend(niche: str) -> dict[str, Any]:
    """Trend info for a single niche (rising / flat / saturated)."""
    if SETTINGS.stub_mode:
        for n in FIXTURE_NICHES:
            if n["name"] == niche:
                return {
                    "niche": niche,
                    "trend": n["trend"],
                    "size": n["size"],
                    "trend_slope": n["trend_slope"],
                }
        return {"niche": niche, "trend": "unknown", "size": 0, "trend_slope": 0.0}
    # Real implementation: compute trend from monthly launches.
    raise NotImplementedError("Trend computation not implemented yet")
