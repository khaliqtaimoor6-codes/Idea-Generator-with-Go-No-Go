"""Build the hand-labelling sheet for the M10 scorer training set.

Each idea gets its top evidence from the real KB snapshot (TF-IDF similarity over card text, at most
2 cards per platform-free duplicate), a student profile, and the six rubrics. The output is one
self-contained HTML page; labels are kept in the browser and exported as JSONL.

    python jobs/finetune/make_sheet.py --snapshot .data/snapshot.jsonl \
        --ideas jobs/finetune/ideas.jsonl --out .data/labelling.html
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
DIMENSIONS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]


def load_snapshot(path: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    cards: dict[str, dict[str, Any]] = {}
    chunks: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        kind, data = row.get("_kind"), row.get("data", {})
        if kind == "card":
            cards[data["id"]] = data
        elif kind == "chunk" and data.get("text"):
            chunks.append(data)
    return cards, chunks


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(text or ""))).strip()


def evidence_for(ideas: list[dict[str, Any]], cards: dict[str, dict[str, Any]], chunks: list[dict[str, Any]],
                 k: int) -> list[list[dict[str, Any]]]:
    texts = [clean(c["text"]) for c in chunks]
    vec = TfidfVectorizer(stop_words="english", sublinear_tf=True, min_df=1)
    m = vec.fit_transform(texts)
    sims = cosine_similarity(vec.transform([i["idea_text"] for i in ideas]), m)
    out = []
    for row in sims:
        picked: list[dict[str, Any]] = []
        seen_cards: set[str] = set()
        for j in row.argsort()[::-1]:
            if row[j] <= 0 or len(picked) >= k:
                break
            ch = chunks[j]
            if ch["card_id"] in seen_cards:
                continue
            seen_cards.add(ch["card_id"])
            card = cards.get(ch["card_id"], {})
            picked.append({"evidence_id": ch["id"], "quote": texts[j][:400], "source": card.get("source", ""),
                           "url": card.get("url", ""), "similarity": round(float(row[j]), 3)})
        out.append(picked)
    return out


def rubrics(folder: Path) -> dict[str, Any]:
    out = {}
    for d in DIMENSIONS:
        r = yaml.safe_load((folder / f"{d}.yaml").read_text(encoding="utf-8"))
        anchors = {int(k): v for k, v in r["anchors"].items()}
        out[d] = {"version": f"{d}@v{r.get('version', 1)}", "anchors": anchors}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True, type=Path)
    ap.add_argument("--ideas", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--rubrics", type=Path, default=ROOT / "rubrics")
    ap.add_argument("--k", type=int, default=5)
    a = ap.parse_args(argv)
    cards, chunks = load_snapshot(a.snapshot)
    ideas = [json.loads(x) for x in a.ideas.read_text(encoding="utf-8").splitlines() if x.strip()]
    from drafts import D as drafts
    for idea, ev in zip(ideas, evidence_for(ideas, cards, chunks, a.k), strict=False):
        idea["evidence"] = ev
        if idea["id"] in drafts:
            pos, sc, effort, blocker, dup, note = drafts[idea["id"]]
            ticked = [ev[i]["evidence_id"] for i in pos if i < len(ev)]
            idea["draft"] = {"scores": dict(zip(DIMENSIONS, sc, strict=True)), "evidence": ticked,
                             "effort": "" if effort is None else str(effort), "blocker": blocker,
                             "duplicate": dup,
                             "note": note, "skip": False, "checked": False}
    page = (Path(__file__).parent / "sheet_template.html").read_text(encoding="utf-8")
    data = json.dumps({"ideas": ideas, "rubrics": rubrics(a.rubrics), "dimensions": DIMENSIONS})
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(page.replace("/*DATA*/null", data.replace("</", "<\\/")), encoding="utf-8")
    print(f"{len(ideas)} ideas, {len(cards)} cards -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
