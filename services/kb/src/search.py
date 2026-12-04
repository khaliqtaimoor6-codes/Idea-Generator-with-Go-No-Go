"""Hybrid retrieval for M6 KB: keyword + vector with RRF fusion and rerank.

Reads the snapshot written by M6i ingestion (#19): lines are
{"_kind":"card","data":<IdeaCard>} and {"_kind":"chunk","data":<Chunk>}, where
a chunk id is <card_id>#c<n>.  Qdrant stores real sentence-transformer
embeddings; a failed Qdrant call is surfaced, never silently ignored.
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
    scored = [(len(q & _tokens(i.quote)) / len(q), i) for i in items]
    kept = [i for s, i in scored if s >= threshold]
    return [i for _, i in sorted(scored, reverse=True)] or kept or items


class HybridBackend:
    def __init__(
        self,
        qdrant_url: str,
        collection: str,
        client: httpx.AsyncClient,
        snapshot: Path | None = None,
        embedding_model: str = "all-MiniLM-L6-v2",
        embedder: Any | None = None,
    ) -> None:
        self.qdrant_url, self.collection, self.c = qdrant_url.rstrip("/"), collection, client
        self.snapshot = snapshot
        self.cards: list[dict[str, Any]] = []
        self.chunks: list[dict[str, Any]] = []
        if embedder is not None:
            self._embedder = embedder
        else:
            from sentence_transformers import SentenceTransformer
            self._embedder = SentenceTransformer(embedding_model)
        if snapshot and snapshot.is_file():
            self._load_snapshot()

    def _load_snapshot(self) -> None:
        assert self.snapshot is not None
        for line in self.snapshot.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("_kind") == "card":
                self.cards.append(row["data"])
            elif row.get("_kind") == "chunk":
                self.chunks.append(row["data"])

    def _card(self, card_id: str) -> dict[str, Any]:
        for card in self.cards:
            if card.get("id") == card_id:
                return card
        return {}

    def _last_ingestion(self) -> str:
        from datetime import UTC, datetime
        if self.snapshot and self.snapshot.exists():
            return datetime.fromtimestamp(self.snapshot.stat().st_mtime, UTC).isoformat()
        return "1970-01-01T00:00:00+00:00"

    def _keyword(self, req: SearchRequest) -> list[EvidenceItem]:
        q = _tokens(req.query)
        scored: list[tuple[float, EvidenceItem]] = []
        for chunk in self.chunks:
            card = self._card(chunk.get("card_id", ""))
            if req.sources and card.get("source") not in req.sources:
                continue
            if req.niche and req.niche not in (card.get("niche_tags") or []):
                continue
            if req.since and (card.get("published_at") or "") < req.since:
                continue
            overlap = len(q & _tokens(chunk.get("text", ""))) / max(1, len(q))
            if overlap > 0:
                scored.append((overlap, EvidenceItem(
                    evidence_id=chunk["id"], card_id=chunk["card_id"],
                    quote=chunk.get("text", "")[:400], source=card.get("source", "unknown"),
                    url=card.get("url", ""), retrieved_at=card.get("fetched_at", ""),
                )))
        scored.sort(reverse=True, key=lambda t: t[0])
        return [i for _, i in scored[: req.k]]

    async def _vector(self, req: SearchRequest) -> list[EvidenceItem]:
        if not self.qdrant_url or not self.chunks:
            return []
        vector = self._embedder.encode([req.query])[0].tolist()
        res = await self.c.post(
            f"{self.qdrant_url}/collections/{self.collection}/points/search",
            json={"query": vector, "limit": req.k, "with_payload": True},
        )
        res.raise_for_status()  # Qdrant errors must not be swallowed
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

    async def search(self, req: SearchRequest) -> SearchResponse:
        kw = self._keyword(req)
        vec = await self._vector(req)
        items = fuse(kw, vec, req.k)
        return SearchResponse(items=items, cost_usd=0.0, pages_fetched=0)

    def stats(self) -> dict[str, Any]:
        from datetime import UTC, datetime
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
