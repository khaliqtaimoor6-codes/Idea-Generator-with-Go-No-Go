"""Tests for the M6 Knowledge Base (stub and real hybrid search)."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from contracts import SearchRequest, SearchResponse
from src.config import Settings
from src.main import StatsResponse, create_app
from src.search import HybridBackend

SNAPSHOT_CARDS = [
    {
        "id": "card_a", "source": "hackernews", "url": "https://x/a", "fetched_at": "2026-11-28T10:00:00Z",
        "published_at": "2026-11-28", "niche_tags": ["edtech"],
        "chunks": [{"index": 0, "text": "finding a study partner for the same course"}],
    },
    {
        "id": "card_b", "source": "github", "url": "https://x/b", "fetched_at": "2026-11-28T09:00:00Z",
        "published_at": "2026-11-27", "niche_tags": ["devtools"],
        "chunks": [{"index": 0, "text": "a tool that matches students by timetable"}],
    },
]


def real_settings(snapshot: str) -> Settings:
    return Settings(
        stub_mode=False, service_name="kb", version="0.2.0",
        qdrant_url="", collection="idea_cards", agentops_url="", tools_url="",
        rerank_threshold=0.0, request_timeout=5.0, snapshot_path=snapshot,
    )


def real_client(snapshot: str) -> TestClient:
    backend = HybridBackend(
        qdrant_url="", collection="idea_cards", client=httpx.AsyncClient(), snapshot=Path(snapshot)
    )
    return TestClient(create_app(settings=real_settings(snapshot), backend=backend))


client = TestClient(create_app())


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
    assert len({i["source"] for i in items}) >= 2


def test_stats_stub_shape():
    res = client.get("/stats").json()
    StatsResponse(**res)
    assert res["cards"] == 1620
    assert res["last_ingestion"] == "2026-11-28T06:00:00Z"


def test_real_keyword_search_and_filters():
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        for c in SNAPSHOT_CARDS:
            f.write(json.dumps(c) + "\n")
        path = f.name
    try:
        c = real_client(path)
        res = c.post(
            "/search", json=SearchRequest(query="study partner course", k=5).model_dump(mode="json")
        ).json()
        SearchResponse(**res)
        assert res["items"][0]["evidence_id"] == "card_a#0"
        res = c.post(
            "/search", json=SearchRequest(query="study", sources=["github"], k=5).model_dump(mode="json")
        ).json()
        assert all(i["source"] == "github" for i in res["items"])
    finally:
        Path(path).unlink()


def test_real_stats_aggregates_snapshot():
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        for c in SNAPSHOT_CARDS:
            f.write(json.dumps(c) + "\n")
        path = f.name
    try:
        c = real_client(path)
        res = c.get("/stats").json()
        StatsResponse(**res)
        assert res["cards"] == 2
        assert res["sources"] == {"hackernews": 1, "github": 1}
        assert res["niche_coverage"] == {"edtech": 1, "devtools": 1}
    finally:
        Path(path).unlink()



def test_last_ingestion_stable_until_snapshot_changes():
    """M2 caches verdicts on last_ingestion; it must not change on every /stats call."""
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        for c in SNAPSHOT_CARDS:
            f.write(json.dumps(c) + "\n")
        path = f.name
    try:
        c = real_client(path)
        first = c.get("/stats").json()["last_ingestion"]
        second = c.get("/stats").json()["last_ingestion"]
        assert first == second  # stable across calls
    finally:
        Path(path).unlink()
