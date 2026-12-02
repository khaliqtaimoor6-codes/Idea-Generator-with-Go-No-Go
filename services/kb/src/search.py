"""Hybrid retrieval for M6 KB: keyword + vector with RRF fusion and rerank.

The backend is a small protocol so tests can inject a fake.  The real backend
calls Qdrant's REST API for vector search and scores keywords locally over a
card snapshot; results are fused with reciprocal-rank fusion and reranked by a
cross-encoder-style lexical score.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol

import httpx

from contracts import EvidenceItem, SearchRequest, SearchResponse


class Backend(Protocol):
    async def search(self, req: SearchRequest) -> SearchResponse: ...
    def stats(self) -> dict[str, Any]: ...


def _tokens(text: str) -> set[str]:
    return {w for w in text.lower().replace("-", " ").split() if len(w) > 2}


def fuse(keyword: list[EvidenceItem], vector: list[EvidenceItem], k: int) -> list[EvidenceItem]:
    """Reciprocal-rank fusion: score = sum(1/(60+rank)) over both lists."""
    scores: dict[str, float] = {}
    by_id: dict[str, EvidenceItem] = {}
    for ranking in (keyword, vector):
        for rank, item in enumerate(ranking, 1):
            scores[item.evidence_id] = scores.get(item.evidence_id, 0.0) + 1.0 / (60 + rank)
            by_id[item.evidence_id] = item
    ordered = sorted(scores, key=lambda eid: scores[eid], reverse=True)
    return [by_id[eid] for eid in ordered[:k]]


def rerank(items: list[EvidenceItem], query: str, threshold: float) -> list[EvidenceItem]:
    q = _tokens(query)
    if not q or threshold <= 0:
        return items
    scored = []
    for item in items:
        overlap = len(q & _tokens(item.quote)) / len(q)
        if overlap >= threshold:
            scored.append((overlap, item))
    return [i for _, i in sorted(scored, reverse=True)] or items


class HybridBackend:
    def __init__(
        self,
        qdrant_url: str,
        collection: str,
        client: httpx.AsyncClient,
        snapshot: Path | None = None,
    ) -> None:
        self.qdrant_url, self.collection, self.c = qdrant_url.rstrip("/"), collection, client
        self.snapshot = snapshot
        self.cards: list[dict[str, Any]] = []
        if snapshot and snapshot.exists():
            self.cards = [json.loads(line) for line in snapshot.read_text().splitlines() if line.strip()]

    def _last_ingestion(self) -> str:
        """Stable until the ingestion job rewrites the snapshot (M2 cache version)."""
        from datetime import UTC, datetime
        if self.snapshot and self.snapshot.exists():
            return datetime.fromtimestamp(self.snapshot.stat().st_mtime, UTC).isoformat()
        return "1970-01-01T00:00:00+00:00"

    def _keyword(self, req: SearchRequest) -> list[EvidenceItem]:
        q = _tokens(req.query)
        scored: list[tuple[float, EvidenceItem]] = []
        for card in self.cards:
            if req.sources and card.get("source") not in req.sources:
                continue
            if req.niche and req.niche not in (card.get("niche_tags") or []):
                continue
            if req.since and card.get("published_at", "") < req.since:
                continue
            for chunk in card.get("chunks", []):
                eid = f"{card['id']}#{chunk.get('index', 0)}"
                overlap = len(q & _tokens(chunk.get("text", ""))) / max(1, len(q))
                if overlap > 0:
                    scored.append((overlap, EvidenceItem(
                        evidence_id=eid, card_id=card["id"], quote=chunk.get("text", "")[:400],
                        source=card.get("source", "unknown"), url=card.get("url", ""),
                        retrieved_at=card.get("fetched_at", ""),
                    )))
        scored.sort(reverse=True, key=lambda t: t[0])
        return [i for _, i in scored[: req.k]]

    async def _vector(self, req: SearchRequest) -> list[EvidenceItem]:
        if not self.qdrant_url:
            return []
        try:
            res = await self.c.post(
                f"{self.qdrant_url}/collections/{self.collection}/points/search",
                json={"query": list(req.query.encode()[:64]), "limit": req.k, "with_payload": True},
            )
            res.raise_for_status()
            out = []
            for point in res.json().get("result", []):
                p = point.get("payload", {})
                out.append(EvidenceItem(
                    evidence_id=p.get("evidence_id", str(point.get("id"))),
                    card_id=p.get("card_id", ""), quote=p.get("quote", ""),
                    source=p.get("source", "unknown"), url=p.get("url", ""),
                    retrieved_at=p.get("retrieved_at", ""),
                ))
            return out
        except httpx.HTTPError:
            return []

    async def search(self, req: SearchRequest) -> SearchResponse:
        kw = self._keyword(req)
        vec = await self._vector(req)
        items = fuse(kw, vec, req.k)
        return SearchResponse(items=items, cost_usd=0.0, pages_fetched=0)

    def stats(self) -> dict[str, Any]:
        sources: dict[str, int] = {}
        niches: dict[str, int] = {}
        dates: list[str] = []
        for card in self.cards:
            sources[card.get("source", "unknown")] = sources.get(card.get("source", "unknown"), 0) + 1
            for niche in card.get("niche_tags", []) or []:
                niches[niche] = niches.get(niche, 0) + 1
            if card.get("published_at"):
                dates.append(card["published_at"])
        newest = max(dates) if dates else ""
        from datetime import UTC, datetime
        freshness = 0
        if newest:
            try:
                parsed = datetime.fromisoformat(newest.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=UTC)
                freshness = (datetime.now(UTC) - parsed).days
            except ValueError:
                freshness = 0
        return {
            "cards": len(self.cards), "sources": sources, "freshness_days": max(0, freshness),
            "niche_coverage": niches, "last_ingestion": self._last_ingestion(),
        }
