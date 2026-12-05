"""Hybrid retrieval for M6 KB: keyword + vector with RRF fusion and rerank.

Reads the snapshot written by M6i ingestion (#19): lines are
{"_kind":"card","data":<IdeaCard>} and {"_kind":"chunk","data":<Chunk>}, where
a chunk id is <card_id>#c<n>.  Qdrant stores real sentence-transformer
embeddings; a failed Qdrant call is surfaced, never silently ignored.
"""
from __future__ import annotations

import asyncio
import json
import uuid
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
        self._mtime = 0.0
        self.indexed = 0  # chunks of the loaded snapshot that are in Qdrant; 0 = vector search off
        self._embedded: set[str] = set()  # chunk ids already in Qdrant (they survive a snapshot reload)
        if embedder is not None:
            self._embedder = embedder
        else:
            from sentence_transformers import SentenceTransformer
            self._embedder = SentenceTransformer(embedding_model)
        if snapshot and snapshot.is_file():
            self._load_snapshot()

    def _load_snapshot(self) -> None:
        assert self.snapshot is not None
        self._mtime = self.snapshot.stat().st_mtime
        self.cards, self.chunks = [], []
        for line in self.snapshot.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("_kind") == "card":
                self.cards.append(row["data"])
            elif row.get("_kind") == "chunk":
                self.chunks.append(row["data"])
        self.indexed = sum(1 for c in self.chunks if c["id"] in self._embedded)

    def doc_freq(self) -> dict[str, int]:
        """How many cards contain each word (for picking specific search terms). Cached per snapshot."""
        if getattr(self, "_df_mtime", None) != self._mtime:
            df: dict[str, int] = {}
            for c in self.cards:
                for w in _tokens(f"{c.get('name', '')} {c.get('summary', '')}"):
                    df[w] = df.get(w, 0) + 1
            self._df, self._df_mtime = df, self._mtime
        return self._df

    def refresh(self) -> bool:
        """Reload when M6i has written a newer snapshot. Returns True if it reloaded."""
        if self.snapshot and self.snapshot.is_file() and self.snapshot.stat().st_mtime != self._mtime:
            self._load_snapshot()
            return True
        return False

    async def index(self, batch: int = 256) -> int:
        """Embed the chunks not yet in Qdrant and upsert them (idempotent: point id = uuid5 of the chunk id).

        Only new chunks are embedded: a deep search that adds 50 cards costs seconds, not a re-embed."""
        snapshot = list(self.chunks)
        chunks = [c for c in snapshot if c["id"] not in self._embedded]
        if not self.qdrant_url or not chunks:
            return 0
        base = f"{self.qdrant_url}/collections/{self.collection}"
        texts = [c.get("text", "") for c in chunks]
        loop = asyncio.get_running_loop()
        vectors = await loop.run_in_executor(
            None, lambda: [v.tolist() for v in self._embedder.encode(texts)])
        if (await self.c.get(base)).status_code == 404:
            res = await self.c.put(base, json={"vectors": {"size": len(vectors[0]), "distance": "Cosine"}})
            res.raise_for_status()
        for i in range(0, len(chunks), batch):
            points = []
            for ch, vec in zip(chunks[i:i + batch], vectors[i:i + batch], strict=True):
                card = self._card(ch.get("card_id", ""))
                pid = str(uuid.uuid5(uuid.NAMESPACE_URL, ch["id"]))
                points.append({"id": pid, "vector": vec, "payload": {
                    "evidence_id": ch["id"], "card_id": ch["card_id"], "quote": ch.get("text", "")[:400],
                    "source": card.get("source", "unknown"), "url": card.get("url", ""),
                    "retrieved_at": card.get("fetched_at", "")}})
            res = await self.c.put(f"{base}/points?wait=true", json={"points": points})
            res.raise_for_status()
        self._embedded.update(c["id"] for c in chunks)
        if snapshot == self.chunks:  # the snapshot did not change while embedding
            self.indexed = sum(1 for c in self.chunks if c["id"] in self._embedded)
        return len(chunks)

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
        if not self.qdrant_url or not self.chunks or not self.indexed:
            return []  # index not built yet: keyword results only (stats shows vector_indexed)
        vector = self._embedder.encode([req.query])[0].tolist()
        res = await self.c.post(
            f"{self.qdrant_url}/collections/{self.collection}/points/search",
            json={"vector": vector, "limit": req.k, "with_payload": True},  # /points/search takes "vector"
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
        self.refresh()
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
            "vector_indexed": self.indexed,
        }
