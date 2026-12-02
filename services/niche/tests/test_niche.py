"""Tests for the M7 Niche & Trend service (stub and real clustering)."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from src.config import Settings
from src.main import create_app

SNAPSHOT = [
    {"id": "c1", "niche_tags": ["edtech"], "published_at": "2026-08-01",
     "chunks": [{"index": 0, "text": "finding a study partner is hard"}]},
    {"id": "c2", "niche_tags": ["edtech"], "published_at": "2026-09-01",
     "chunks": [{"index": 0, "text": "no tool for timetable matching"}]},
    {"id": "c3", "niche_tags": ["edtech"], "published_at": "2026-09-01",
     "chunks": [{"index": 0, "text": "students need study partners"}]},
    {"id": "c4", "niche_tags": ["edtech"], "published_at": "2026-10-01",
     "chunks": [{"index": 0, "text": "matching by timetable is useful"}]},
    {"id": "c5", "niche_tags": ["edtech"], "published_at": "2026-10-01",
     "chunks": [{"index": 0, "text": "need a study partner finder"}]},
    {"id": "c6", "niche_tags": ["devtools"], "published_at": "2026-10-01",
     "chunks": [{"index": 0, "text": "a tool for local notes"}]},
]


def real_settings() -> Settings:
    return Settings(
        stub_mode=False, service_name="niche", version="0.2.0", snapshot_path="",
        agentops_url="", rising_slope=0.1, saturated_slope=-0.05, min_niche_size=2,
    )


client = TestClient(create_app())


def test_health_ready():
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/ready")
    assert r.json()["status"] == "ready"
    assert r.json()["stub_mode"] is True


def test_niches_stub_returns_fixture():
    res = client.get("/niches?wish=edtech&goal=portfolio").json()
    assert len(res) == 1
    assert res[0]["name"] == "edtech"
    assert res[0]["trend"] == "rising"
    assert res[0]["size"] == 140


def test_gaps_stub_returns_fixture():
    res = client.get("/gaps?niche=edtech").json()
    assert len(res) == 1
    assert res[0]["niche"] == "edtech"
    assert res[0]["gap"] == "No tool matches study partners by timetable"
    assert res[0]["evidence_ids"] == ["card_8f21#c2", "card_77a1#c0"]


def test_real_clusters_and_trend():
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        for c in SNAPSHOT:
            f.write(json.dumps(c) + "\n")
        path = f.name
    try:
        c = TestClient(create_app(settings=real_settings(), snapshot=Path(path)))
        res = c.get("/niches").json()
        assert len(res) == 1
        assert res[0]["name"] == "edtech"
        assert res[0]["size"] == 5
        assert res[0]["trend"] == "rising"
        assert len(res[0]["monthly"]) == 3
    finally:
        Path(path).unlink()


def test_real_gaps_cite_evidence():
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        for c in SNAPSHOT:
            f.write(json.dumps(c) + "\n")
        path = f.name
    try:
        c = TestClient(create_app(settings=real_settings(), snapshot=Path(path)))
        res = c.get("/gaps?niche=edtech").json()
        assert len(res) >= 1
        assert all(g["evidence_ids"] for g in res)
        assert all(g["niche"] == "edtech" for g in res)
    finally:
        Path(path).unlink()


def test_wish_phrase_matches_niches():
    """Taimoor: 'tools for students' returned 0 niches; it should find devtools."""
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        for c in SNAPSHOT:
            f.write(json.dumps(c) + "\n")
        path = f.name
    try:
        c = TestClient(create_app(settings=real_settings(), snapshot=Path(path)))
        res = c.get("/niches?wish=tools%20for%20students").json()
        assert len(res) >= 1  # was 0 before the fix
        assert any("dev" in n["name"] or "edtech" in n["name"] for n in res)
    finally:
        Path(path).unlink()
