"""Tests for M10t prep: reads M6i's #19 snapshot, anti-leakage, split by idea."""
from __future__ import annotations

from pathlib import Path

from jobs.finetune.prepare import DIMENSIONS, build_examples, load_cards, split_by_idea

FIXTURE = Path(__file__).resolve().parents[3] / "eval" / "fixtures" / "ingested_cards.jsonl"


def test_load_cards_reads_m6i_snapshot():
    cards = load_cards(str(FIXTURE))
    assert len(cards) >= 10
    assert all(c.get("chunks") for c in cards)
    assert all("#c" in ch["id"] for c in cards for ch in c["chunks"])


def test_all_dimensions_covered():
    cards = load_cards(str(FIXTURE))
    examples = build_examples(cards, set())
    assert {e["dimension"] for e in examples} == set(DIMENSIONS)


def test_evidence_ids_are_real_m6i_ids():
    cards = load_cards(str(FIXTURE))
    examples = build_examples(cards, set())
    assert examples
    assert all(all("#c" in eid for eid in ex["evidence_ids"]) for ex in examples)


def test_split_by_idea_no_leakage():
    examples = build_examples(load_cards(str(FIXTURE)), set())
    train, test = split_by_idea(examples)
    assert set(e["idea_id"] for e in train).isdisjoint(e["idea_id"] for e in test)


def test_labelled_ideas_excluded():
    cards = load_cards(str(FIXTURE))
    forbidden = {cards[0]["name"].strip().lower()}
    examples = build_examples(cards, forbidden)
    assert all(cards[0]["name"] not in e["idea_text"] for e in examples)
