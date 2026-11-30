"""Tests for the M6i Ingestion service."""
from __future__ import annotations

from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


def test_health_ready():
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/ready")
    assert r.json()["status"] == "ready"


def test_ingest_basic():
    body = {
        "items": [
            {
                "name": "Study Buddy AI Basic",
                "summary": "AI that matches study partners by course and timetable.",
                "url": "https://example.com/study-buddy-basic",
                "source": "hackernews",
            }
        ]
    }
    res = client.post("/ingest", json=body)
    assert res.status_code == 200
    data = res.json()
    assert data["ingested"] == 1
    assert data["deduped"] == 0
    assert len(data["cards"]) == 1
    assert len(data["chunks"]) >= 1


def test_ingest_dedup_by_url():
    body = {
        "items": [
            {
                "name": "Study Buddy A",
                "summary": "AI that matches study partners.",
                "url": "https://example.com/dedup-url-a",
                "source": "hackernews",
            },
            {
                "name": "Study Buddy A v2",
                "summary": "Second entry same URL.",
                "url": "https://example.com/dedup-url-a",
                "source": "hackernews",
            },
        ]
    }
    res = client.post("/ingest", json=body)
    assert res.status_code == 200
    data = res.json()
    assert data["ingested"] == 1
    assert data["deduped"] == 1


def test_ingest_dedup_near_dup_name():
    body = {
        "items": [
            {
                "name": "Study Buddy AI",
                "summary": "AI that matches study partners.",
                "url": "https://example.com/neardup-a",
                "source": "hackernews",
            },
            {
                "name": "Study Buddy AI Pro",
                "summary": "Almost the same name.",
                "url": "https://example.com/neardup-b",
                "source": "hackernews",
            },
        ]
    }
    res = client.post("/ingest", json=body)
    assert res.status_code == 200
    data = res.json()
    assert data["ingested"] == 1
    assert data["deduped"] == 1


def test_chunks_keep_card_id():
    body = {
        "items": [
            {
                "name": "Chunky",
                "summary": "word " * 500,
                "url": "https://example.com/chunky-test",
                "source": "hackernews",
            }
        ]
    }
    res = client.post("/ingest", json=body)
    assert res.status_code == 200
    data = res.json()
    assert data["chunks"][0]["card_id"] == data["cards"][0]["id"]
