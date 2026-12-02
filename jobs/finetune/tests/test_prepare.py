"""Tests for M10t data preparation: anti-leakage, split by idea, coverage."""
from __future__ import annotations

from jobs.finetune.prepare import DIMENSIONS, build_examples, split_by_idea


def card(i: int, name: str = "Study partner tool") -> dict:
    return {
        "id": f"card_{i}",
        "name": f"{name} {i}",
        "summary": "AI that matches students by timetable",
        "chunks": [{"index": 0, "text": "finding a study partner is hard"}],
    }


def test_all_dimensions_covered():
    examples = build_examples([card(i) for i in range(10)], set())
    assert {e["dimension"] for e in examples} == set(DIMENSIONS)
    assert len(examples) == 60  # 10 cards x 6 dimensions


def test_evidence_ids_format():
    examples = build_examples([card(1)], set())
    assert all(e["evidence_ids"] == ["card_1#0"] for e in examples)


def test_split_by_idea_no_leakage():
    examples = build_examples([card(i) for i in range(10)], set())
    train, test = split_by_idea(examples)
    assert set(e["idea_id"] for e in train).isdisjoint(e["idea_id"] for e in test)


def test_labelled_ideas_excluded():
    forbidden = {"study partner tool 1"}
    examples = build_examples([card(i) for i in range(3)], forbidden)
    assert all("study partner tool 1" not in e["idea_text"] for e in examples)
