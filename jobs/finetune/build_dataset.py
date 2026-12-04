"""Turn exported labels into chat-format train/test JSONL for QLoRA, split by idea.

    python jobs/finetune/build_dataset.py --labels jobs/finetune/labels/m10-labels.jsonl \
        --rubrics rubrics --out jobs/finetune/data

The prompt carries everything the scorer sees at serving time (rubric anchors, idea, student profile, evidence
quotes with ids). The answer is one JSON object. An abstention is score 0, confidence 0, no evidence ids.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "model-server" / "src"))
from prompt import EXTRA, SYSTEM, build_prompt, load_anchors  # noqa: E402  (same prompt M10 serves with)

LABELLED_CONFIDENCE = 0.8  # a single human-checked label, not certainty


def answer(row: dict[str, Any]) -> dict[str, Any]:
    abstain = row["confidence"] == 0
    out: dict[str, Any] = {"score": 0 if abstain else row["score"],
                           "confidence": 0 if abstain else LABELLED_CONFIDENCE,
                           "evidence_ids": [] if abstain else row["evidence_ids"],
                           "reason": "not enough evidence to judge" if abstain else (row.get("reason") or "")}
    if row["dimension"] in EXTRA:
        key = EXTRA[row["dimension"]]
        out[key] = None if abstain else row.get(key)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", required=True, type=Path)
    ap.add_argument("--rubrics", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--test-frac", type=float, default=0.2)
    ap.add_argument("--seed", type=int, default=13)
    a = ap.parse_args(argv)
    rows = [json.loads(x) for x in a.labels.read_text(encoding="utf-8").splitlines() if x.strip()]
    rub = load_anchors(a.rubrics)
    ideas = sorted({r["idea_id"] for r in rows})
    random.Random(a.seed).shuffle(ideas)
    test_ids = set(ideas[: max(1, round(len(ideas) * a.test_frac))])
    a.out.mkdir(parents=True, exist_ok=True)
    split: dict[str, list[str]] = {"train": [], "test": []}
    for r in rows:
        user = build_prompt(r["dimension"], rub[r["dimension"]], r["idea_text"], r["profile"], r["evidence"])
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user},
                {"role": "assistant", "content": json.dumps(answer(r))}]
        rec = {"messages": msgs, "idea_id": r["idea_id"], "dimension": r["dimension"],
               "valid_ids": [e["evidence_id"] for e in r["evidence"]]}
        split["test" if r["idea_id"] in test_ids else "train"].append(json.dumps(rec))
    for name, lines in split.items():
        (a.out / f"{name}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"train {len(split['train'])} / test {len(split['test'])} rows; test ideas: {sorted(test_ids)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
