"""Niche clustering and trend labels from the KB card snapshot.

Real ingestion (#19) sets no niche_tags, so niches come from card text:
known keyword buckets first (whole-word, stemmed), then TF-IDF + average-linkage
clustering of the unmatched cards, named by their top non-stop-word terms.
Gaps quote complaint phrases and cite the real <card_id>#c<n> ids from #19.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

NICHE_KEYWORDS = {
    "edtech": ("student", "study", "course", "class", "learn", "timetable",
               "lecture", "textbook", "campus", "school", "teacher", "flashcard"),
    "devtools": ("developer", "code", "git", "markdown", "api", "docker", "dockerfile",
                 "open source", "tool", "software", "programming", "deploy", "cli", "lint"),
    "fintech": ("budget", "bank", "expense", "money", "finance", "price",
                "spending", "invoice", "payment", "invest"),
    "health": ("health", "exercise", "workout", "fitness", "medical",
               "patient", "clinic", "therapy"),
    "research": ("research", "coauthor", "paper", "scientist", "citation",
                 "thesis", "literature", "experiment"),
    "hobby": ("plant", "garden", "hobby", "photo", "game", "collect",
              "craft", "music", "film"),
    "agriculture": ("farm", "crop", "wheat", "irrigat", "soil", "moisture",
                    "yield", "harvest", "tractor"),
    "renting": ("rent", "tenant", "lease", "landlord", "deposit", "repair",
                "evict", "housing"),
    "freight": ("freight", "truck", "load", "broker", "ship", "logistic",
                "carrier", "dispatch"),
}

GAP_PATTERNS = (
    r"struggle\s+to", r"no\s+simple\s+way", r"wish\s+existed",
    r"wish\s+there\s+was", r"still\s+.*\s+by\s+phone", r"takes?\s+our\s+team\s+days",
    r"hard\s+to", r"difficult\s+to", r"no\s+tool", r"problem", r"pain",
    r"lack\s+of", r"need\s+a", r"manual", r"spreadsheet",
)

IRREGULAR = {"leaves": "leaf", "classes": "class"}


def _stem(word: str) -> str:
    """Consistent light stemmer: strip -ing/-ers/-er/-es/-s/-al."""
    if word in IRREGULAR:
        return IRREGULAR[word]
    for suffix in ("ing", "ers", "er", "es", "al", "s"):
        if len(word) > 4 and word.endswith(suffix):
            stem = word[: -len(suffix)]
            if len(stem) > 2 and stem[-1] == stem[-2]:
                stem = stem[:-1]
            return stem
    return word


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z]{2,}", text.lower())
    return [_stem(w) for w in words if w not in ENGLISH_STOP_WORDS]


def _whole_word_match(text: str, words: tuple[str, ...]) -> bool:
    stems = {_stem(w) for w in words}
    return bool(set(_tokens(text)) & stems)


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


def _tfidf_clusters(cards: list[dict[str, Any]], distance: float = 0.72
                    ) -> dict[str, list[dict[str, Any]]]:
    """Agglomerative average-linkage clustering over TF-IDF of card text."""
    if not cards:
        return {}
    texts = [f"{c.get('name', '')} {c.get('summary', '')}" for c in cards]
    vec = TfidfVectorizer(stop_words="english", tokenizer=_tokens, lowercase=False,
                          token_pattern=None)
    try:
        X = vec.fit_transform(texts)
    except ValueError:  # every card was stop-words only: no vocabulary, nothing to cluster
        return {}
    # A card whose text is all stop-words has a zero vector; cosine distance is undefined for it,
    # so it cannot join a niche (and has no term to name one by). Cluster the others.
    keep = [i for i in range(X.shape[0]) if X[i].nnz]
    cards, X = [cards[i] for i in keep], X[keep]
    if X.shape[0] == 0:
        return {}
    if X.shape[0] == 1:
        labels = [0]
    else:
        model = AgglomerativeClustering(n_clusters=None, metric="cosine",
                                        linkage="average", distance_threshold=distance)
        labels = model.fit_predict(X.toarray())

    groups: dict[int, list[int]] = defaultdict(list)
    for idx, label in enumerate(labels):
        groups[int(label)].append(idx)

    terms = vec.get_feature_names_out()
    names: dict[int, str] = {}
    for label, idxs in groups.items():
        scores = X[idxs].sum(axis=0).A1
        top = [terms[i] for i in scores.argsort()[::-1] if scores[i] > 0][:2]
        names[label] = "-".join(top) or "topic"
    return {names[label]: [cards[i] for i in idxs] for label, idxs in groups.items()}


def cluster(cards: list[dict[str, Any]], chunks: list[dict[str, Any]],
            rising: float, saturated: float,
            min_size: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    by_niche: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unmatched: list[dict[str, Any]] = []
    for c in cards:
        tags = list(c.get("niche_tags") or [])
        if not tags:
            tags = [n for n, words in NICHE_KEYWORDS.items() if _whole_word_match(
                f"{c.get('name', '')} {c.get('summary', '')}", words)]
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
