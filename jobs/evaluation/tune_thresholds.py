"""Tune the verdict thresholds on the labelled set (Guide Section 10), without re-running the models.

    python jobs/evaluation/tune_thresholds.py eval/results/eval-<ts>.json [--out eval/results/tuning.json]

Takes the verdict cards from one run_eval.py run, re-applies M11's own classify() with every candidate
(T_go, T_no, floor, min_confidence) and every single-weight change of +/-20 % (the difference shared among the
other weights, as in M11's sensitivity check), and keeps the setting with the best agreement, breaking ties by
fewer false GOs (human NO-GO, system GO), then by the smallest change from the starting values.
Gate failures and abstentions do not depend on thresholds, so they keep their verdict.
Prints and saves the before and after confusion matrices, and lists scored ideas that no setting can
separate: the same six scores but different human labels.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "verdict"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "libs" / "contracts" / "src"))
from jobs.evaluation.run_eval import LABELS, agreement, confusion  # noqa: E402
from src.config import load_config  # noqa: E402  (services/verdict)
from src.engine import DIMENSIONS, classify  # noqa: E402

START = {"t_go": 70.0, "t_no": 50.0, "floor": 1.5, "min_confidence": 0.5}


WEIGHT_CHANGES: list[tuple[str, float] | None] = [None]
WEIGHT_CHANGES += [(d.value, f) for d in DIMENSIONS for f in (0.8, 1.2)]


def shift_weights(w: dict[str, float], change: tuple[str, float] | None) -> dict[str, float]:
    """One weight times f; the difference is shared among the others in proportion, so the sum stays 100."""
    if change is None:
        return w
    dim, f = change
    new = w[dim] * f
    rest = sum(v for k, v in w.items() if k != dim)
    return {k: (new if k == dim else v * (100 - new) / rest) for k, v in w.items()}


def relabel(card: dict[str, Any] | None, cfg: Any, wchange: tuple[str, float] | None = None) -> str:
    """The verdict this card gets under cfg. Only the scored path depends on the thresholds."""
    if not card:
        return "FAILED"
    gate_failed = any(v == "fail" for v in card["gates"].values())
    abstained = any(s["confidence"] == 0 and not s["evidence_ids"] for s in card["scores"])
    if gate_failed or abstained:
        return str(card["verdict"])
    if card["confidence"] < cfg.min_confidence:
        return "INSUFFICIENT_EVIDENCE"
    values = {d: next(s["score"] for s in card["scores"] if s["dimension"] == d.value) for d in DIMENSIONS}
    return classify(values, shift_weights(card["weights"], wchange), cfg)[0]


def evaluate(rows: list[dict[str, Any]], cfg: Any,
             wchange: tuple[str, float] | None = None) -> dict[str, Any]:
    pairs = [(r["human"], relabel(r["verdict"], cfg, wchange)) for r in rows]
    return {"agreement": agreement(pairs), "confusion": confusion(pairs),
            "false_go": sum(1 for h, s in pairs if h == "NO-GO" and s == "GO")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_json", type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "eval" / "results" / "tuning.json")
    a = ap.parse_args(argv)
    lines = (ROOT / "eval" / "labelled" / "ideas.jsonl").read_text(encoding="utf-8").splitlines()
    labelled = {json.loads(x)["id"]: json.loads(x) for x in lines if x.strip()}
    rows = [r for r in json.loads(a.eval_json.read_text(encoding="utf-8"))["items"]
            if not labelled.get(r["id"], {}).get("injection")]
    base = replace(load_config(ROOT / "config" / "verdict.json"), **START)
    before = evaluate(rows, base)
    best: tuple[Any, ...] | None = None
    tried = 0
    for t_go, t_no, floor, mc, wc in itertools.product(range(55, 86, 5), range(30, 61, 5),
                                                       (1.0, 1.5, 2.0, 2.5), (0.4, 0.5, 0.6), WEIGHT_CHANGES):
        if t_no >= t_go:
            continue
        tried += 1
        cfg = replace(base, t_go=float(t_go), t_no=float(t_no), floor=floor, min_confidence=mc)
        res = evaluate(rows, cfg, wc)
        change = (abs(t_go - 70) + abs(t_no - 50) + 10 * abs(floor - 1.5) + 100 * abs(mc - 0.5)
                  + (wc is not None))
        key = (-res["agreement"]["accuracy"], res["false_go"], change)
        if best is None or key < best[0]:
            settings = {"t_go": t_go, "t_no": t_no, "floor": floor, "min_confidence": mc,
                        "weights": "goal presets" if wc is None else f"{wc[0]} x{wc[1]:g}"}
            best = (key, settings, res)
    assert best is not None
    scored = sum(1 for r in rows if relabel(r["verdict"], base) in ("GO", "PIVOT", "NO-GO")
                 and r["verdict"] and r["verdict"].get("score") is not None)
    # Scored ideas with identical scores but different human labels: no threshold or weight separates them.
    groups: dict[str, set[str]] = {}
    ids: dict[str, list[str]] = {}
    for r in rows:
        v = r["verdict"]
        if v and v.get("score") is not None:
            k = ",".join(f"{s['score']:g}" for s in sorted(v["scores"], key=lambda s: s["dimension"]))
            groups.setdefault(k, set()).add(r["human"])
            ids.setdefault(k, []).append(f"{r['id']}:{r['human']}")
    unseparable = {k: ids[k] for k, labels in groups.items() if len(labels) > 1}
    out = {"n": len(rows), "scored": scored, "settings_tried": tried, "unseparable": unseparable,
           "labels": LABELS,
           "before": {"settings": {**START, "weights": "goal presets"}, **before},
           "after": {"settings": best[1], **best[2]}}
    a.out.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({k: {"settings": out[k]["settings"], "accuracy": out[k]["agreement"]["accuracy"],
                          "false_go": out[k]["false_go"]} for k in ("before", "after")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
