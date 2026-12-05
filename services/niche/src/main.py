"""M7 Niche & Trend: GET /niches, GET /gaps and GET /trend/{name}.

Stub mode returns fixtures; real mode clusters the KB card snapshot into named
niches with monthly time series and rising/flat/saturated labels, and derives
gaps from recurring complaint chunks that cite evidence ids.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel

from src.clusters import cluster, load_cards
from src.config import Settings, load_settings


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


def create_app(settings: Settings | None = None, snapshot: Path | None = None) -> FastAPI:
    s = settings or load_settings()
    snap = snapshot or (Path(s.snapshot_path) if s.snapshot_path else Path(""))
    state: dict[str, Any] = {"mtime": None, "niches": [], "gaps": []}

    def current() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Re-cluster when M6i has written a newer snapshot (the file is shared with M6i)."""
        mtime = snap.stat().st_mtime if snap.is_file() else 0.0
        if mtime != state["mtime"]:
            cards, chunks = load_cards(snap)
            state["niches"], state["gaps"] = (
                cluster(cards, chunks, s.rising_slope, s.saturated_slope, s.min_niche_size)
                if cards else ([], []))
            state["mtime"] = mtime
        return state["niches"], state["gaps"]

    current()

    app = FastAPI(title="niche")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, object]:
        return {"status": "ready", "stub_mode": s.stub_mode}

    @app.get("/niches", response_model=list[Niche])
    def niches(wish: str = "", goal: str = "portfolio") -> list[Niche]:
        if s.stub_mode:
            return [Niche(
                name="edtech", trend="rising", size=140, trend_slope=0.31,
                monthly=[{"month": "2026-10", "launches": 12, "mentions": 40}],
            )]
        result = current()[0]
        if wish:
            # A wish is a phrase ("tools for students"), not a niche name;
            # match on any significant word so it can find devtools/edtech.
            words = {w.lower() for w in wish.replace("-", " ").split() if len(w) > 3}
            stop = {"this", "that", "with", "from", "tool", "tools"}
            keywords = words - stop
            def matches(n: dict[str, object]) -> bool:
                name = str(n["name"]).lower().replace("-", " ")
                return any(k in name or k.rstrip("s") in name for k in keywords)
            result = [n for n in result if matches(n)] or result
        return [Niche(**n) for n in result]

    @app.get("/gaps", response_model=list[Gap])
    def gaps(niche: str = "") -> list[Gap]:
        if s.stub_mode:
            return [Gap(
                niche="edtech", gap="No tool matches study partners by timetable",
                evidence_ids=["card_8f21#c2", "card_77a1#c0"],
            )]
        result = current()[1]
        if niche:
            result = [g for g in result if g["niche"] == niche]
        return [Gap(**g) for g in result]

    @app.get("/trend/{name}")
    def trend(name: str) -> dict[str, object]:
        for n in current()[0]:
            if n["name"] == name:
                return {"niche": name, "trend": n["trend"],
                        "size": n["size"], "trend_slope": n["trend_slope"]}
        return {"niche": name, "trend": "unknown", "size": 0, "trend_slope": 0.0}

    return app


app = create_app()
