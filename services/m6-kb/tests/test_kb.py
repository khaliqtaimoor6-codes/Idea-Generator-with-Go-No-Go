"""Tests for the M6 Knowledge Base stub."""
from __future__ import annotations

from fastapi.testclient import TestClient

from contracts import SearchRequest, SearchResponse
from src.main import app

client = TestClient(app)


def test_health_ready():
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/ready")
    assert r.json()["status"] == "ready"
    assert r.json()["stub_mode"] is True


def test_search_stub_returns_fixture():
    req = SearchRequest(query="study partners", k=5)
    res = client.post("/search", json=req.model_dump(mode="json")).json()
    assert res["items"][0]["evidence_id"] == "card_8f21#c2"
    assert res["cost_usd"] == 0.0


def test_stats_stub_returns_expected_shape():
    res = client.get("/stats").json()
    assert res["cards"] == 1620
    assert res["freshness_days"] == 2
    assert "hackernews" in res["sources"]


def test_search_response_validates():
    res = client.post("/search", json={"query": "x"}).json()
    SearchResponse(**res)
