"""Tests for M6 KB: real search over data produced by M6i (#19), no internet."""
from __future__ import annotations

import json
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
    be.indexed = len(be.chunks)  # vector search is on once the index is built
    c = TestClient(create_app(settings=settings(), backend=be))
    with pytest.raises(httpx.HTTPStatusError):
        c.post("/search", json=SearchRequest(query="study", k=5).model_dump(mode="json"))


def test_last_ingestion_stable():
    c = real_client()
    assert c.get("/stats").json()["last_ingestion"] == c.get("/stats").json()["last_ingestion"]


class FakeQdrant:
    """Records collection creation and upserts; answers searches with the first stored point."""

    def __init__(self) -> None:
        self.created, self.points = False, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        import json
        path = req.url.path
        if req.method == "GET" and path == "/collections/idea_cards":
            return httpx.Response(200 if self.created else 404, json={})
        if req.method == "PUT" and path == "/collections/idea_cards":
            self.created = True
            return httpx.Response(200, json={"result": True})
        if req.method == "PUT" and path.endswith("/points"):
            self.points += json.loads(req.content)["points"]
            return httpx.Response(200, json={"result": {}})
        if path.endswith("/points/search"):
            if "vector" not in json.loads(req.content):  # real Qdrant answers 400 without it
                return httpx.Response(400, json={"status": {"error": "missing field `vector`"}})
            return httpx.Response(200, json={"result": [{"id": self.points[0]["id"], "payload": self.points[0]["payload"]}]})
        return httpx.Response(404)


def test_index_embeds_every_chunk_and_enables_vector_search():
    import asyncio
    q = FakeQdrant()
    be = HybridBackend(qdrant_url="http://qdrant:6333", collection="idea_cards",
                       client=httpx.AsyncClient(transport=httpx.MockTransport(q)), snapshot=FIXTURE,
                       embedder=FakeEmbedder())
    assert be.indexed == 0
    n = asyncio.run(be.index())
    assert q.created and n == len(be.chunks) == len(q.points) == be.indexed
    assert len({p["id"] for p in q.points}) == n  # one point per chunk, stable ids
    assert q.points[0]["payload"]["evidence_id"].startswith("card_")
    asyncio.run(be.index())  # re-running upserts the same ids, no duplicates
    assert len({p["id"] for p in q.points}) == n


def test_refresh_picks_up_a_new_snapshot(tmp_path):
    import os
    snap = tmp_path / "snapshot.jsonl"
    snap.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    be = HybridBackend(qdrant_url="", collection="idea_cards", client=httpx.AsyncClient(),
                       snapshot=snap, embedder=FakeEmbedder())
    before = len(be.cards)
    lines = [ln for ln in snap.read_text(encoding="utf-8").splitlines() if '"_kind": "card"' in ln][:1]
    snap.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.utime(snap, (1, 1))
    assert be.refresh() and len(be.cards) == 1 < before
    assert not be.refresh()


def test_search_terms_are_specific_and_early():
    from src.main import search_terms
    df = {"open": 900, "source": 800, "tracker": 40, "markdown": 3, "local": 60, "notes": 50}
    assert search_terms("A local-first Markdown note-taking app that stores notes as plain files", df, 1000) == \
        "local markdown note taking stores"
    assert search_terms("an app for students", df, 1000) == ""


class FakeDeepNet:
    """M4 scouts and M6i: the scouts find two items for the query, M6i writes them into the snapshot."""

    def __init__(self, snap: Path) -> None:
        self.snap, self.calls = snap, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(f"{req.url.host}{req.url.path}")
        if req.url.host == "scouts":
            assert json.loads(req.content)["query"]
            return httpx.Response(200, json={"results": [{"source": "github", "items": [
                {"name": "timetable-buddy", "summary": "match classmates by timetable", "url": "https://g/t",
                 "source": "github"}]}, {"source": "hackernews", "items": []}], "fetched_at": "x"})
        if req.url.host == "m6i":
            card = {"id": "card_new", "name": "timetable-buddy", "summary": "match classmates by timetable",
                    "source": "github", "url": "https://g/t", "fetched_at": "2026-12-05T00:00:00Z"}
            chunk = {"id": "card_new#c0", "card_id": "card_new", "text": "match classmates by timetable",
                     "chunk_index": 0}
            with self.snap.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"_kind": "card", "data": card}) + "\n")
                f.write(json.dumps({"_kind": "chunk", "data": chunk}) + "\n")
            import os
            os.utime(self.snap, (1e9, 2e9))  # a new mtime, as a real write would give
            return httpx.Response(200, json={"ingested": 1})
        return httpx.Response(404)


def test_deep_search_scouts_ingests_and_finds_the_new_card(tmp_path):
    import shutil
    from dataclasses import replace

    from src.config import load_settings
    from src.main import create_app
    snap = tmp_path / "snapshot.jsonl"
    shutil.copy(FIXTURE, snap)
    net, q = FakeDeepNet(snap), FakeQdrant()

    def route(req: httpx.Request) -> httpx.Response:
        return q(req) if req.url.host == "qdrant" else net(req)
    transport = httpx.MockTransport(route)
    be = HybridBackend(qdrant_url="http://qdrant:6333", collection="idea_cards",
                       client=httpx.AsyncClient(transport=transport), snapshot=snap, embedder=FakeEmbedder())
    s = replace(load_settings(), stub_mode=False, scouts_url="http://scouts:8000", m6i_url="http://m6i:8000",
                index_interval=0, snapshot_path=str(snap))
    from fastapi.testclient import TestClient
    with TestClient(create_app(settings=s, backend=be, transport=transport)) as c:
        before = len(be.chunks)
        res = c.post("/search", json={"query": "match classmates by timetable", "k": 5, "deep": True}).json()
    assert "scouts/scout" in net.calls and "m6i/ingest" in net.calls
    assert len(be.chunks) == before + 1
    assert any(i["evidence_id"] == "card_new#c0" for i in res["items"])
    assert res["pages_fetched"] == 2
    assert len(q.points) == before + 1  # only the new chunk would be embedded on the next call


def test_search_without_deep_does_not_scout(tmp_path):
    from dataclasses import replace

    from src.config import load_settings
    from src.main import create_app
    calls = []
    transport = httpx.MockTransport(lambda r: calls.append(r.url.host) or httpx.Response(404))
    be = HybridBackend(qdrant_url="", collection="idea_cards", client=httpx.AsyncClient(transport=transport),
                       snapshot=FIXTURE, embedder=FakeEmbedder())
    s = replace(load_settings(), stub_mode=False, scouts_url="http://scouts:8000", m6i_url="http://m6i:8000",
                index_interval=0)
    from fastapi.testclient import TestClient
    with TestClient(create_app(settings=s, backend=be, transport=transport)) as c:
        c.post("/search", json={"query": "study partner", "k": 3})
    assert "scouts" not in calls
