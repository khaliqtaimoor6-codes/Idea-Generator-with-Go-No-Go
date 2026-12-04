"""Niche clustering and trend labels from the KB card snapshot.

Groups cards by their `niche_tags`, builds monthly time series from
`published_at`, labels each niche rising/flat/saturated by least-squares slope,
and derives gaps from recurring complaint phrases that cite evidence ids.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def load_cards(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read the snapshot written by M6i (#19): _kind card/chunk lines.

    Returns (cards, chunks) with chunks carrying the real <card_id>#c<n> id.
    """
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
    """Least-squares slope over equally spaced monthly buckets."""
    if len(series) < 2:
        return 0.0
    n = len(series)
    xs = list(range(n))
    mx = sum(xs) / n
    my = sum(series) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, series, strict=True))
    den = sum((x - mx) ** 2 for x in xs)
    return num / den if den else 0.0


def cluster(cards: list[dict[str, Any]], chunks: list[dict[str, Any]],
            rising: float, saturated: float,
            min_size: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    # Real ingestion (#19) does not set niche_tags, so derive niches from the
    # card text. Keyword buckets are a simple, deterministic clustering that
    # works on public titles/summaries without an embedding model.
    NICHE_KEYWORDS = {
        "edtech": ("student", "study", "course", "class", "learn", "timetable",
                   "lecture", "textbook", "campus"),
        "devtools": ("developer", "code", "git", "markdown", "api", "docker", "open source", "tool"),
        "fintech": ("budget", "bank", "expense", "money", "finance", "price", "spending"),
        "health": ("health", "exercise", "workout", "fitness", "medical"),
        "research": ("research", "coauthor", "paper", "scientist", "citation"),
        "hobby": ("plant", "garden", "hobby", "photo", "game"),
    }
    by_niche: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in cards:
        tags = list(c.get("niche_tags") or [])
        if not tags:
            text = f"{c.get('name', '')} {c.get('summary', '')}".lower()
            for niche, words in NICHE_KEYWORDS.items():
                if any(w in text for w in words):
                    tags.append(niche)
        for niche in tags:
            by_niche[niche].append(c)

    niches: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    complaint = re.compile(r"(hard|difficult|no tool|problem|pain|lack|need)", re.I)
    for niche, members in sorted(by_niche.items()):
        monthly: Counter[str] = Counter()
        for c in members:
            if c.get("published_at"):
                monthly[_month(c["published_at"])] += 1
        months = sorted(monthly)
        series = [monthly[m] for m in months]
        slope = _slope(series)
        trend = "rising" if slope >= rising else "saturated" if slope <= saturated else "flat"
        if len(members) >= min_size:
            niches.append({
                "name": niche, "trend": trend, "size": len(members),
                "trend_slope": round(slope, 3),
                "monthly": [{"month": m, "launches": monthly[m], "mentions": monthly[m]} for m in months],
            })
        member_ids = {c["id"] for c in members}
        for chunk in chunks:
            if chunk.get("card_id") not in member_ids:
                continue
            text = chunk.get("text", "")
            if complaint.search(text):
                gaps.append({
                    "niche": niche, "gap": text[:200],
                    "evidence_ids": [chunk["id"]],  # real <card_id>#c<n> from #19
                })
    return niches, gaps[:20]
