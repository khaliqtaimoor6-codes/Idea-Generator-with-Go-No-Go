"""Tests for the M6 Knowledge Base stub."""
from __future__ import annotations

from fastapi.testclient import TestClient

from contracts import SearchRequest, SearchResponse
from src.main import StatsResponse, app

client = TestClient(app)


def test_health_ready():
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/ready")
    assert r.json()["status"] == "ready"
    assert r.json()["stub_mode"] is True


def test_search_stub_returns_four_cards_two_platforms():
    req = SearchRequest(query="study partners", k=5)
    res = client.post("/search", json=req.model_dump(mode="json")).json()
    SearchResponse(**res)
    items = res["items"]
    assert len(items) == 4
    platforms = {i["source"] for i in items}
    assert len(platforms) >= 2
    assert "hackernews" in platforms


def test_search_response_validates_against_contract():
    res = client.post("/search", json={"query": "x"}).json()
    SearchResponse(**res)


def test_stats_returns_expected_shape():
    res = client.get("/stats").json()
    StatsResponse(**res)
    assert res["cards"] == 1620
    assert res["freshness_days"] == 2
    assert res["last_ingestion"] == "2026-11-28T06:00:00Z"
    assert set(res["sources"]) >= {"hackernews", "github"}
    assert set(res["niche_coverage"]) >= {"edtech"}
