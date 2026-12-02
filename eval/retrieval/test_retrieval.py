"""Retrieval quality gate: recall@5 on 24 queries against the real M6 KB.

In CI with KB_URL set, calls the KB's POST /search endpoint over HTTP. Locally
(KB_URL unset) uses the same card/chunk data M6i #19 wrote via a keyword search,
so the gate runs without a live service. RECALL_AT5_BASELINE is the floor; a
regression below it fails CI. Default floor is > 0 so an empty result fails.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pytest

REPO = Path(__file__).resolve().parents[2]
QUERIES = Path(__file__).with_name("queries.jsonl")
FIXTURE = REPO / "eval" / "fixtures" / "ingested_cards.jsonl"
BASELINE = float(os.environ.get("RECALL_AT5_BASELINE", "0.1"))
KB_URL = os.environ.get("KB_URL", "").rstrip("/")


def load_queries() -> list[dict]:
    return [json.loads(line) for line in QUERIES.read_text().splitlines() if line.strip()]


def load_cards() -> list[dict]:
    cards: list[dict] = []
    chunks: list[dict] = []
    for line in FIXTURE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        (cards if row.get("_kind") == "card" else chunks).append(row["data"])
    by_id = {c["id"]: c for c in cards}
    for ch in chunks:
        by_id.setdefault(ch["card_id"], {}).setdefault("chunks", []).append(ch)
    return list(by_id.values())


def _tokens(text: str) -> set[str]:
    return {w for w in text.lower().replace("-", " ").split() if len(w) > 2}


def local_search(query: str, k: int = 5) -> set[str]:
    """Keyword search over the actual M6i snapshot (no hand-written cards)."""
    q = _tokens(query)
    scored = []
    for card in load_cards():
        text = " ".join(c.get("text", "") for c in card.get("chunks", []))
        overlap = len(q & _tokens(text)) / max(1, len(q))
        if overlap > 0:
            scored.append((overlap, card["id"]))
    scored.sort(reverse=True)
    return {cid for _, cid in scored[:k]}


def kb_search(query: str, k: int = 5) -> set[str]:
    resp = httpx.post(f"{KB_URL}/search", json={"query": query, "k": k}, timeout=30.0)
    resp.raise_for_status()
    return {item["card_id"] for item in resp.json()["items"]}


def recall_at5(query: dict) -> float:
    expected = set(query["expected_card_ids"])
    if not expected:
        return 0.0
    got = kb_search(query["query"]) if KB_URL else local_search(query["query"])
    return len(expected & got) / len(expected)


def test_snapshot_exists():
    assert FIXTURE.exists(), "shared M6i snapshot missing - run ingestion first"


def test_queries_file_has_20plus():
    assert len(load_queries()) >= 20


@pytest.mark.parametrize("query", load_queries(), ids=lambda q: q["id"])
def test_recall_at5_above_baseline(query: dict):
    assert recall_at5(query) >= BASELINE, (
        f"recall@5 for {query['id']} below baseline {BASELINE}"
    )


def test_overall_recall():
    qs = load_queries()
    overall = sum(recall_at5(q) for q in qs) / len(qs)
    assert overall >= BASELINE, f"overall recall@5 {overall:.2f} below baseline {BASELINE}"
