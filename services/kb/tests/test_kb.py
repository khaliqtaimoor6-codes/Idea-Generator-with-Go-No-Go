"""Tests for M6 KB: real search over data produced by M6i (#19), no internet."""
from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from contracts import SearchRequest, SearchResponse
from src.config import Settings
from src.main import StatsResponse, create_app
from src.search import HybridBackend

FIXTURE = Path(__file__).resolve().parents[3] / "eval" / "fixtures" / "ingested_cards.jsonl"


class FakeEmbedder:
    def encode(self, texts: list[str]) -> list:
        class V:
            def __init__(self, t: str) -> None:
                self.v = [float(len(t)), float(sum(t.encode()) % 100)]
            def tolist(self) -> list[float]:
                return self.v
        return [V(t) for t in texts]


def settings() -> Settings:
    return Settings(
        stub_mode=False, service_name="kb", version="0.2.0",
        qdrant_url="", collection="idea_cards", agentops_url="", tools_url="",
        rerank_threshold=0.0, request_timeout=5.0, snapshot_path=str(FIXTURE),
        embedding_model="test",
    )


def real_client() -> TestClient:
    backend = HybridBackend(
        qdrant_url="", collection="idea_cards", client=httpx.AsyncClient(),
        snapshot=FIXTURE, embedder=FakeEmbedder(),
    )
    return TestClient(create_app(settings=settings(), backend=backend))


client = TestClient(create_app())


def test_health_ready():
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json()["stub_mode"] is True


def test_stub_returns_four_cards_two_platforms():
    res = client.post("/search", json=SearchRequest(query="study partners", k=5).model_dump(mode="json")).json()
    SearchResponse(**res)
    assert len(res["items"]) == 4
    assert len({i["source"] for i in res["items"]}) >= 2


def test_real_search_finds_ingested_cards():
    """The real KB must return results on data #19 actually wrote (was 0)."""
    res = real_client().post(
        "/search", json=SearchRequest(query="study partner", k=5).model_dump(mode="json")
    ).json()
    SearchResponse(**res)
    assert len(res["items"]) >= 1
    # Evidence ids must be the <card_id>#c<n> ids #19 wrote, not card#0
    assert all("#c" in i["evidence_id"] and i["card_id"] in i["evidence_id"] for i in res["items"])


def test_real_search_source_filter():
    res = real_client().post(
        "/search", json=SearchRequest(query="study", sources=["github"], k=5).model_dump(mode="json")
    ).json()
    assert all(i["source"] == "github" for i in res["items"])


def test_real_stats_from_ingested_data():
    res = real_client().get("/stats").json()
    StatsResponse(**res)
    assert res["cards"] == 12
    assert res["sources"] == {"hackernews": 3, "github": 5, "producthunt": 4}
    assert res["niche_coverage"]["edtech"] == 4


def test_qdrant_errors_are_surfaced():
    """A Qdrant 500 must not be swallowed into an empty result."""
    def failing(req: httpx.Request) -> httpx.Response:
        return httpx.Response(500)
    be = HybridBackend(
        qdrant_url="http://qdrant:6333", collection="idea_cards",
        client=httpx.AsyncClient(transport=httpx.MockTransport(failing)),
        snapshot=FIXTURE, embedder=FakeEmbedder(),
    )
    c = TestClient(create_app(settings=settings(), backend=be))
    with pytest.raises(httpx.HTTPStatusError):
        c.post("/search", json=SearchRequest(query="study", k=5).model_dump(mode="json"))


def test_last_ingestion_stable():
    c = real_client()
    assert c.get("/stats").json()["last_ingestion"] == c.get("/stats").json()["last_ingestion"]
