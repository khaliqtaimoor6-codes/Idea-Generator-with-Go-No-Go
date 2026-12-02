"""Tests for M6i Ingestion: IdeaCard, <card_id>#c<n> evidence ids, persistence."""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from contracts import IdeaCard
from src.config import Settings
from src.main import create_app


def settings(snapshot: str) -> Settings:
    return Settings(
        stub_mode=False, service_name="m6i", version="0.2.0",
        tools_url="http://tools:8000", dedupe_threshold=0.85, snapshot_path=snapshot,
    )


def item(name: str, url: str, summary: str = "AI matching study partners by timetable") -> dict:
    return {"name": name, "url": url, "summary": summary, "source": "hackernews"}


client = TestClient(create_app())


def test_health_ready():
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json()["status"] == "ready"


def test_ingest_returns_ideacards_and_evidence_ids():
    c = TestClient(create_app(settings=settings("")))
    res = c.post("/ingest", json={"items": [item("Study Buddy AI Basic", "https://example.com/basic")]})
    data = res.json()
    IdeaCard(**data["cards"][0])  # validates against the shared contract
    assert data["ingested"] == 1 and data["deduped"] == 0
    cid = data["cards"][0]["id"]
    assert all(ch["id"].startswith(f"{cid}#c") for ch in data["chunks"])
    assert all(ch["card_id"] == cid for ch in data["chunks"])


def test_dedup_by_url_and_name():
    c = TestClient(create_app(settings=settings("")))
    res = c.post("/ingest", json={"items": [
        item("Study Buddy A", "https://example.com/a"),
        item("Study Buddy A", "https://example.com/a"),
    ]}).json()
    assert res["ingested"] == 1 and res["deduped"] == 1
    res = c.post("/ingest", json={"items": [
        item("Study Buddy AI", "https://example.com/b"),
        item("Study Buddy AI Pro", "https://example.com/c"),
    ]}).json()
    assert res["ingested"] == 1 and res["deduped"] == 1


def test_scout_shaped_items_are_stored():
    """Taimoor fed two scout-shaped items; previously 0 were stored."""
    c = TestClient(create_app(settings=settings("")))
    items = [
        {"name": "Study Buddy", "summary": "pain", "url": "https://example.com/s1", "source": "hackernews"},
        {"name": "Timetable Match", "summary": "pain", "url": "https://example.com/s2", "source": "reddit"},
    ]
    res = c.post("/ingest", json={"items": items}).json()
    assert res["ingested"] == 2 and res["deduped"] == 0


def test_persistence_across_restart():
    """A restart must reload the snapshot, not re-ingest the same URL."""
    with tempfile.TemporaryDirectory() as d:
        snap = str(Path(d) / "cards.jsonl")
        first = TestClient(create_app(settings=settings(snap)))
        assert first.post("/ingest", json={"items": [item("Persistent", "https://example.com/p")]}).json()["ingested"] == 1

        restarted = TestClient(create_app(settings=settings(snap)))
        assert len(restarted.get("/cards").json()) == 1
        res = restarted.post("/ingest", json={"items": [item("Persistent", "https://example.com/p")]}).json()
        assert res["ingested"] == 0 and res["deduped"] == 1
