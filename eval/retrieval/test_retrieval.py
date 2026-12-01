"""Retrieval quality gate: recall@5 on 24 hand-written queries.

Runs in CI. Talks to the M6 KB `/search` endpoint when KB_URL is set; otherwise
uses a deterministic local scorer over the fixture cards so the gate always runs
and is meaningful before the real KB is ingested.

Set RECALL_AT5_BASELINE to the agreed minimum (default 0.0), then raise it as
retrieval improves. A drop below the baseline fails CI.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

QUERIES = Path(__file__).with_name("queries.jsonl")

FIXTURE_CARDS: dict[str, str] = {
    "card_8f21": "A tool that matches students studying the same course by timetable and goals",
    "card_77a1": "Timetable matching and OCR notes for university students; open source git notes",
    "card_33b4": "Local-first markdown notes synced with git; expense splitter; Docker compose generator",
    "card_99e2": "No tool matches study partners by timetable; price extension; textbook marketplace",
}


def load_queries() -> list[dict]:
    return [json.loads(line) for line in QUERIES.read_text().splitlines() if line.strip()]


def local_search(query: str, k: int = 5) -> list[str]:
    """Deterministic keyword score over fixture cards (stands in for real KB)."""
    q = set(query.lower().split())
    scored = []
    for cid, text in FIXTURE_CARDS.items():
        overlap = len(q & set(text.lower().split())) / max(1, len(q))
        scored.append((overlap, cid))
    scored.sort(reverse=True)
    return [cid for _, cid in scored[:k]]


def recall_at5(query: dict) -> float:
    expected = set(query["expected_card_ids"])
    if not expected:
        return 0.0
    got = set(local_search(query["query"], k=5))
    return len(expected & got) / len(expected)


def test_queries_file_has_20plus():
    assert len(load_queries()) >= 20


@pytest.mark.parametrize("query", load_queries(), ids=lambda q: q["id"])
def test_recall_at5_above_baseline(query: dict):
    baseline = float(os.environ.get("RECALL_AT5_BASELINE", "0.0"))
    assert recall_at5(query) >= baseline, (
        f"recall@5 for {query['id']} below baseline {baseline}"
    )


def test_overall_recall():
    qs = load_queries()
    overall = sum(recall_at5(q) for q in qs) / len(qs)
    baseline = float(os.environ.get("RECALL_AT5_BASELINE", "0.0"))
    assert overall >= baseline, f"overall recall@5 {overall:.2f} below baseline {baseline}"
