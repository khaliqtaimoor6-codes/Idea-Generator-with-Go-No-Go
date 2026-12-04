"""Tests for M7 Niche: reads the snapshot M6i #19 actually writes."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.config import Settings
from src.main import create_app

FIXTURE = Path(__file__).resolve().parents[3] / "eval" / "fixtures" / "ingested_cards.jsonl"


def real_settings(snapshot: str) -> Settings:
    return Settings(
        stub_mode=False, service_name="niche", version="0.2.0", snapshot_path=snapshot,
        agentops_url="", rising_slope=0.1, saturated_slope=-0.05, min_niche_size=1,
    )


client = TestClient(create_app())


def test_health_ready():
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json()["stub_mode"] is True


def test_stub_returns_fixture():
    res = client.get("/niches?wish=edtech&goal=portfolio").json()
    assert res[0]["name"] == "edtech" and res[0]["trend"] == "rising"


def test_real_clusters_from_ingested_data():
    """Must find niches in data #19 wrote, not hand-written fixtures."""
    assert FIXTURE.exists(), "shared fixture from M6i missing"
    c = TestClient(create_app(settings=real_settings(str(FIXTURE))))
    res = c.get("/niches").json()
    assert len(res) >= 1
    assert any(n["name"] == "edtech" for n in res)
    assert any(n["name"] == "devtools" for n in res)


def test_real_gaps_cite_ingested_evidence_ids():
    c = TestClient(create_app(settings=real_settings(str(FIXTURE))))
    res = c.get("/gaps?niche=edtech").json()
    assert len(res) >= 1
    for g in res:
        assert g["evidence_ids"]
        # ids must be the <card_id>#c<n> form from #19, not card#0
        assert all("#c" in eid for eid in g["evidence_ids"])


def test_wish_phrase_matches_niches():
    c = TestClient(create_app(settings=real_settings(str(FIXTURE))))
    res = c.get("/niches?wish=tools%20for%20students").json()
    assert len(res) >= 1


def test_real_ingestion_cards_without_tags_are_clustered():
    """Taimoor: real ingestion sets no niche_tags; M7 must still find niches."""
    import json
    import tempfile
    from pathlib import Path
    cards = [
        {"id": "card_1", "name": "Study Buddy", "summary": "help students find study partners for a course",
         "published_at": "2026-11-28", "source": "hackernews", "url": "https://x/1",
         "fetched_at": "2026-11-28", "niche_tags": [], "text": "study partners"},
        {"id": "card_2", "name": "Timetable Match", "summary": "match students by timetable and lecture schedule",
         "published_at": "2026-11-28", "source": "github", "url": "https://x/2",
         "fetched_at": "2026-11-28", "niche_tags": [], "text": "timetable"},
        {"id": "card_3", "name": "Budget App", "summary": "student budget tracker for expenses",
         "published_at": "2026-11-28", "source": "github", "url": "https://x/3",
         "fetched_at": "2026-11-28", "niche_tags": [], "text": "budget"},
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        for c in cards:
            f.write(json.dumps({"_kind": "card", "data": c}) + "\n")
        p = f.name
    try:
        c = TestClient(create_app(settings=real_settings(p)))
        res = c.get("/niches").json()
        assert len(res) >= 1, "real cards with no niche_tags must still cluster"
        assert any(n["name"] == "edtech" for n in res)
    finally:
        Path(p).unlink()
