"""M10t fine-tuning: turn KB cards into (idea, evidence, dimension) examples.

    python jobs/finetune/prepare.py --kb-snapshot k8s/snapshot.jsonl \
        --out jobs/finetune/data --min-examples 300 --hand-check 60

Rules (BAJWA_ONBOARDING.md step 10):
- 300+ examples covering all six dimensions and all score levels
- draft labels with the hosted model, then hand-check 60+
- split by idea (80/20), never by example, to avoid leakage
- NEVER use ideas from eval/labelled/ for training
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

DIMENSIONS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
LABELLED_IDEAS = Path(__file__).resolve().parents[2] / "eval" / "labelled" / "ideas.jsonl"


DEDUPE_THRESHOLD = 0.85


def is_near_labelled(text: str, labelled: set[str]) -> bool:
    """Exclude near-duplicates of labelled-set ideas, not just exact text."""
    from difflib import SequenceMatcher
    t = text.strip().lower()
    return any(SequenceMatcher(None, t, known).ratio() >= DEDUPE_THRESHOLD for known in labelled)


def labelled_texts() -> set[str]:
    """Idea texts that must never appear in training (verdict tuning set)."""
    if not LABELLED_IDEAS.exists():
        return set()
    out: set[str] = set()
    for line in LABELLED_IDEAS.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.add(json.loads(line)["idea_text"].strip().lower())
    return out


def load_cards(path: str) -> list[dict[str, Any]]:
    """Read M6i's #19 snapshot: _kind card/chunk lines, chunks carry real ids."""
    p = Path(path)
    if not p.is_file():
        return []
    cards: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("_kind") == "card":
            cards.append(row["data"])
        elif row.get("_kind") == "chunk":
            chunks.append(row["data"])
    by_id = {c["id"]: c for c in cards}
    for ch in chunks:
        by_id.setdefault(ch["card_id"], {}).setdefault("chunks", []).append(ch)
    return list(by_id.values())


def build_examples(cards: list[dict[str, Any]], forbidden: set[str]) -> list[dict[str, Any]]:
    """One example per (card, dimension); score drafted from features as a placeholder.

    A real run replaces `score` with the hosted model's judgement; this function
    produces the structure and guarantees the split/anti-leakage rules.
    """
    examples: list[dict[str, Any]] = []
    seen: set[str] = set()
    for card in cards:
        idea = (card.get("name") or card.get("summary") or "").strip()
        if not idea or is_near_labelled(idea, forbidden):
            continue
        evidence_ids = [
            c["id"] for c in card.get("chunks", []) if c.get("text")
        ]
        if not evidence_ids:
            evidence_ids = [f"{card['id']}#c0"]
        for dim in DIMENSIONS:
            key = f"{card['id']}|{dim}"
            if key in seen:
                continue
            seen.add(key)
            examples.append({
                "id": hashlib.sha256(key.encode()).hexdigest()[:12],
                "idea_id": card["id"],
                "idea_text": idea,
                "dimension": dim,
                "evidence_ids": evidence_ids,
                "score": None,  # filled by hosted model, then 60+ hand-checked
                "hand_checked": False,
            })
    return examples


def split_by_idea(examples: list[dict[str, Any]], train_frac: float = 0.8
                  ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split by idea id so no idea appears in both train and test."""
    ids = sorted({e["idea_id"] for e in examples})
    cut = int(len(ids) * train_frac)
    train_ids, test_ids = set(ids[:cut]), set(ids[cut:])
    return (
        [e for e in examples if e["idea_id"] in train_ids],
        [e for e in examples if e["idea_id"] in test_ids],
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kb-snapshot", required=True)
    ap.add_argument("--out", default="jobs/finetune/data")
    ap.add_argument("--min-examples", type=int, default=300)
    ap.add_argument("--hand-check", type=int, default=60)
    a = ap.parse_args(argv)

    cards = load_cards(a.kb_snapshot)
    examples = build_examples(cards, labelled_texts())
    if len(examples) < a.min_examples:
        import sys
        print(f"only {len(examples)} examples; need {a.min_examples} - ingest more cards", file=sys.stderr)
        return 1

    train, test = split_by_idea(examples)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train.jsonl", train), ("test.jsonl", test)):
        (out / name).write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    print(f"wrote {len(train)} train / {len(test)} test examples to {out}")
    print(f"hand-check at least {a.hand_check} draft labels before training")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
