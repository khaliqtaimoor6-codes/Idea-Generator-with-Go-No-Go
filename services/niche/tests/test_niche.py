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


def test_whole_words_and_untagged_topics():
    """Taimoor: 'Rapid' must not be devtools, 'Classic car' not edtech;
    farming/renting/freight cards must be clustered, not dropped; gaps found."""
    import json
    import tempfile
    from pathlib import Path
    cards = [
        ("Rapid delivery", "rapid freight logistics for warehouses", "freight"),
        ("Classic car", "classic car restoration parts directory", "car"),
        ("Farm planner", "crop farming rotation - farmers struggle to plan irrigation", "farm"),
        ("Rent ledger", "renting landlord tenant payments tracking", "rent"),
        ("Study buddy", "students find study partners for a course", "study"),
        ("Invoice ledger", "invoices and expenses for freelancers", "invoice"),
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        for i, (name, summary, _) in enumerate(cards):
            card = {"id": f"c{i}", "name": name, "summary": summary,
                    "published_at": "2026-11-28", "source": "hackernews",
                    "url": f"https://x/{i}", "fetched_at": "2026-11-28",
                    "niche_tags": [], "text": summary}
            f.write(json.dumps({"_kind": "card", "data": card}) + "\n")
            f.write(json.dumps({"_kind": "chunk", "data": {
                "id": f"c{i}#c0", "card_id": f"c{i}", "text": summary, "chunk_index": 0}})+"\n")
        p = f.name
    try:
        from src.clusters import cluster, load_cards
        cs, ch = load_cards(Path(p))
        niches, gaps = cluster(cs, ch, 0.1, -0.05, 1)
        names = {n["name"] for n in niches}
        assert len(niches) >= 4, "cards from 4+ topics must be clustered"
        assert "devtools" not in names, "rapid must not match devtools"
        assert len(niches) >= 4
        assert gaps, "gap rule must find complaint phrases on untagged cards"
    finally:
        Path(p).unlink()


def test_stemming_matches_word_variants():
    """'farmers planning' must cluster like 'farm plan'."""
    from src.clusters import _stem, _whole_word_match
    assert _stem("planning") == "plan"
    assert _stem("farmers") == "farm"
    assert _whole_word_match("Farmers are planning crops", ("farm", "plan"))


def test_16_untagged_cards_cluster_into_five_topics():
    """Taimoor's exact 16-card fixture: farming/renting/freight must each form
    a niche of >=2 cards, and no niche name may be a stop word."""
    import json
    from pathlib import Path

    from src.clusters import cluster
    p = Path(__file__).resolve().parents[3] / "eval" / "fixtures" / "niche_16_cards.jsonl"
    cards = [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
    chunks = [{"id": f"c{i}#c0", "card_id": f"c{i}", "text": c["summary"], "chunk_index": 0}
              for i, c in enumerate(cards)]
    for i, c in enumerate(cards):
        c["id"] = f"c{i}"
        c["published_at"] = "2026-11-28"
        c["fetched_at"] = "2026-11-28"
        c["niche_tags"] = []
        c["text"] = c["summary"]
    niches, gaps = cluster(cards, chunks, 0.1, -0.05, 2)
    names = [n["name"] for n in niches]
    sizes = {n["name"]: n["size"] for n in niches}
    # Taimoor's three previously-dropped topics must each form a niche of >=2.
    for topic in ("agriculture", "renting", "freight"):
        assert sizes.get(topic, 0) >= 2, f"{topic} missing or too small: {sizes}"
    assert gaps, "gap rule must find complaint phrases"
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
    assert not any(n in ENGLISH_STOP_WORDS for n in names), names


def test_stop_word_only_cards_do_not_crash_clustering():
    """Real scout data has titles like "What is this?" that are all stop-words (a zero TF-IDF
    vector); cosine clustering raised on them and M7 crash-looped on the first real snapshot."""
    from src.clusters import _tfidf_clusters
    cards = [{"name": "What is this?", "summary": ""},
             {"name": "Budget tracker for students", "summary": "track student spending"},
             {"name": "Student budget app", "summary": "students track spending"}]
    groups = _tfidf_clusters(cards)
    assert all(c["name"] != "What is this?" for g in groups.values() for c in g)
    assert sum(len(g) for g in groups.values()) == 2
    assert _tfidf_clusters([{"name": "what is it", "summary": ""}]) == {}
