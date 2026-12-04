"""Niche clustering and trend labels from the KB card snapshot.

Real ingestion (#19) sets no niche_tags, so niches come from card text:
known keyword buckets first (whole-word), then TF-IDF clustering of the
unmatched cards, named by their top terms. Gaps quote complaint phrases and
cite the real <card_id>#c<n> chunk ids from #19.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

NICHE_KEYWORDS = {
    "edtech": ("student", "study", "course", "class", "learn", "timetable",
               "lecture", "textbook", "campus", "school", "teacher"),
    "devtools": ("developer", "code", "git", "markdown", "api", "docker",
                 "open source", "tool", "software", "programming", "deploy"),
    "fintech": ("budget", "bank", "expense", "money", "finance", "price",
                "spending", "invoice", "payment", "invest"),
    "health": ("health", "exercise", "workout", "fitness", "medical",
               "patient", "clinic", "therapy"),
    "research": ("research", "coauthor", "paper", "scientist", "citation",
                 "thesis", "literature", "experiment"),
    "hobby": ("plant", "garden", "hobby", "photo", "game", "collect",
              "craft", "music", "film"),
}

GAP_PATTERNS = (
    r"struggle\s+to", r"no\s+simple\s+way", r"wish\s+existed", r"wish\s+there\s+was",
    r"still\s+.*\s+by\s+phone", r"hard\s+to", r"difficult\s+to", r"no\s+tool",
    r"problem", r"pain", r"lack\s+of", r"need\s+a", r"manual", r"spreadsheet",
)


def load_cards(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cards: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    if not path or not path.is_file():
        return cards, chunks
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("_kind") == "card":
            cards.append(row["data"])
        elif row.get("_kind") == "chunk":
            chunks.append(row["data"])
    return cards, chunks


def _month(date: str) -> str:
    return date[:7]


def _slope(series: list[int]) -> float:
    if len(series) < 2:
        return 0.0
    n = len(series)
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(series) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, series, strict=True))
    den = sum((x - mx) ** 2 for x in xs)
    return num / den if den else 0.0


def _stem(word: str) -> str:
    """Light stemmer: strip common suffixes so planning/plans -> plan."""
    for suffix in ("ing", "ers", "er", "ies", "es", "s"):
        if len(word) > 4 and word.endswith(suffix):
            stem = word[:-len(suffix)]
            if len(stem) > 2 and stem[-1] == stem[-2]:  # planning -> plann -> plan
                stem = stem[:-1]
            return stem
    return word


def _words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]{3,}", text.lower())}


def _whole_word_match(text: str, words: tuple[str, ...]) -> bool:
    stems = {_stem(w) for w in words}
    return bool(_words(text) & stems)


def _tfidf_clusters(cards: list[dict[str, Any]], threshold: float = 0.12
                    ) -> dict[str, list[dict[str, Any]]]:
    if not cards:
        return {}
    docs = [_words(f"{c.get('name', '')} {c.get('summary', '')}") for c in cards]
    n = len(docs)
    df: Counter[str] = Counter()
    for d in docs:
        df.update(d)
    idf = {w: math.log((1 + n) / (1 + c)) + 1 for w, c in df.items()}
    vecs = []
    for d in docs:
        tf = Counter(d)
        norm = math.sqrt(sum((tf[w] * idf[w]) ** 2 for w in tf)) or 1.0
        vecs.append({w: tf[w] * idf[w] / norm for w in tf})

    assigned: dict[int, str] = {}
    clusters: dict[str, list[int]] = defaultdict(list)
    for i in range(n):
        if i in assigned:
            continue
        label = "-".join(sorted(vecs[i], key=lambda w: vecs[i][w], reverse=True)[:2]) or "topic"
        clusters[label].append(i)
        assigned[i] = label
        for j in range(i + 1, n):
            if j in assigned:
                continue
            sim = sum(v * vecs[j].get(k, 0.0) for k, v in vecs[i].items())
            if sim >= threshold:
                clusters[label].append(j)
                assigned[j] = label
    return {label: [cards[i] for i in idxs] for label, idxs in clusters.items()}


def cluster(cards: list[dict[str, Any]], chunks: list[dict[str, Any]],
            rising: float, saturated: float,
            min_size: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    by_niche: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unmatched: list[dict[str, Any]] = []
    for c in cards:
        tags = list(c.get("niche_tags") or [])
        text = f"{c.get('name', '')} {c.get('summary', '')}"
        if not tags:
            tags = [n for n, words in NICHE_KEYWORDS.items() if _whole_word_match(text, words)]
        if tags:
            for niche in tags:
                by_niche[niche].append(c)
        else:
            unmatched.append(c)

    for label, members in _tfidf_clusters(unmatched).items():
        by_niche[label].extend(members)

    niches: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    gap_re = re.compile("|".join(GAP_PATTERNS), re.I)
    for niche, members in sorted(by_niche.items()):
        monthly: Counter[str] = Counter()
        for c in members:
            if c.get("published_at"):
                monthly[_month(c["published_at"])] += 1
        months = sorted(monthly)
        slope = _slope([monthly[m] for m in months])
        trend = "rising" if slope >= rising else "saturated" if slope <= saturated else "flat"
        if len(members) >= min_size:
            niches.append({
                "name": niche, "trend": trend, "size": len(members),
                "trend_slope": round(slope, 3),
                "monthly": [{"month": m, "launches": monthly[m], "mentions": monthly[m]} for m in months],
            })
        member_ids = {c["id"] for c in members}
        for chunk in chunks:
            if chunk.get("card_id") in member_ids and gap_re.search(chunk.get("text", "")):
                gaps.append({
                    "niche": niche, "gap": chunk.get("text", "")[:200],
                    "evidence_ids": [chunk["id"]],
                })
    return niches, gaps[:20]
