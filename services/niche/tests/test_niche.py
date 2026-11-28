"""Tests for the M7 Niche & Trend stub."""
from __future__ import annotations

from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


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
