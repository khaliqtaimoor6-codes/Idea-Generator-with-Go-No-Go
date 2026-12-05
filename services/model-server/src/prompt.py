"""The scorer prompt. Training (jobs/finetune/build_dataset.py) and serving both use this file, so the
fine-tuned model sees the same text at serving time that it was trained on.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

SYSTEM = (
    "You score a student's project idea on one dimension using the rubric. Higher is better for the student. "
    "Use only the evidence given and cite the evidence ids that support the score. "
    "If the evidence is not enough to judge, abstain: score 0, confidence 0, evidence_ids []. "
    "Answer with one JSON object only."
)
EXTRA = {"feasibility": "estimated_effort_hours", "risk": "risk_blocker", "competition": "duplicate_product"}
QUOTE_CHARS = 400  # the training quotes were cut to this length
MAX_EVIDENCE = 5  # training showed the model the top 5 chunks per idea


def load_anchors(folder: Path) -> dict[str, str]:
    """Rubric anchors per dimension, highest score first."""
    out = {}
    for f in folder.glob("*.yaml"):
        r = yaml.safe_load(f.read_text(encoding="utf-8"))
        if r and "anchors" in r:
            ranked = sorted(r["anchors"].items(), reverse=True)
            out[r["dimension"]] = "\n".join(f"{k}: {v}" for k, v in ranked)
    return out


def _num(x: Any) -> str:
    return f"{float(x):g}" if isinstance(x, int | float) else str(x)


def build_prompt(dimension: str, rubric: str, idea_text: str, profile: dict[str, Any],
                 evidence: list[dict[str, Any]]) -> str:
    ev = "\n".join(f"[{e['evidence_id']}] ({e.get('source', '')}) {str(e.get('quote', ''))[:QUOTE_CHARS]}"
                   for e in evidence) or "(none)"
    extra = f'\nAlso return "{EXTRA[dimension]}".' if dimension in EXTRA else ""
    p = profile
    return (f"Dimension: {dimension}\nRubric:\n{rubric}\n\nIdea: {idea_text}\n"
            f"Student: {_num(p['hours_per_week'])} h/week for {_num(p['weeks_available'])} weeks, "
            f"team of {_num(p['team_size'])}, "
            f"skills: {', '.join(p.get('skills') or []) or 'none listed'}, goal: {p.get('goal', '')}\n\n"
            f"Evidence:\n{ev}\n\n"
            f"Return JSON with score (0-5), confidence (0-1), evidence_ids, reason.{extra}")


def parse_answer(text: str) -> dict[str, Any]:
    """Pull the JSON object out of the model's reply (it may wrap it in a code fence)."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON object in model output")
    out = json.loads(m.group(0))
    if not isinstance(out, dict):
        raise ValueError("model output is not a JSON object")
    return out
