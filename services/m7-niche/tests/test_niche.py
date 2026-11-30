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
    res = client.get("/niches").json()
    assert len(res) == 3
    names = [n["name"] for n in res]
    assert "edtech" in names
    assert "devtools" in names
    assert "ai-infra" in names


def test_gaps_stub_returns_expected():
    res = client.get("/gaps").json()
    assert len(res) == 2
    edtech_gap = next(g for g in res if g["niche"] == "edtech")
    assert edtech_gap["gap"] == "No tool matches study partners by timetable"
    assert edtech_gap["evidence_ids"] == ["card_8f21#c2", "card_77a1#c0"]


def test_trend_endpoint():
    res = client.get("/trend/edtech").json()
    assert res["trend"] == "rising"
    assert res["size"] == 140


def test_niches_filter_by_wish():
    res = client.get("/niches?wish=dev").json()
    assert len(res) == 1
    assert res[0]["name"] == "devtools"
