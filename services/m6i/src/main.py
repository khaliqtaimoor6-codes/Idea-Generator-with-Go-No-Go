"""M6i Ingestion: turn scout items into contracts.IdeaCard cards and chunks.

- dedupe by URL (exact) and near-duplicate name
- chunk keeping card_id; evidence ids are <card_id>#c<n>
- cards and chunks are persisted to a snapshot so a restart does not re-ingest
"""
from __future__ import annotations

import difflib
import hashlib
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel

from contracts import IdeaCard
from src.config import Settings, load_settings


class Chunk(BaseModel):
    id: str  # <card_id>#c<n>
    card_id: str
    text: str
    chunk_index: int


class IngestIn(BaseModel):
    items: list[dict[str, Any]]


class IngestOut(BaseModel):
    ingested: int
    deduped: int
    cards: list[IdeaCard]
    chunks: list[Chunk]


class Store:
    """Persisted card/chunk store; a restart reloads it rather than re-ingesting."""

    def __init__(self, path: str, threshold: float) -> None:
        self.path = Path(path) if path else None
        self.threshold = threshold
        self.cards: list[IdeaCard] = []
        self.chunks: list[Chunk] = []
        self.urls: set[str] = set()
        self.names: list[str] = []
        if self.path and self.path.is_file():
            self._load()

    def _load(self) -> None:
        assert self.path is not None
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("_kind") == "chunk":
                self.chunks.append(Chunk(**row["data"]))
            else:
                c = IdeaCard(**row["data"])
                self.cards.append(c)
                self.urls.add(c.url)
                self.names.append(c.name)

    def save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps({"_kind": "card", "data": c.model_dump(mode="json")}) for c in self.cards]
        lines += [json.dumps({"_kind": "chunk", "data": ch.model_dump(mode="json")}) for ch in self.chunks]
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def near_dup(self, name: str) -> bool:
        # real_quick_ratio and quick_ratio are cheap upper bounds on ratio(), so checking them first
        # gives the same answer while skipping the slow comparison for almost every pair.
        sm = difflib.SequenceMatcher(None, b=name)
        for seen in self.names:
            sm.set_seq1(seen)
            if (sm.real_quick_ratio() >= self.threshold and sm.quick_ratio() >= self.threshold
                    and sm.ratio() >= self.threshold):
                return True
        return False


def _stable_id(url: str, name: str) -> str:
    return "card_" + hashlib.sha256(f"{url}|{name}".encode()).hexdigest()[:12]


def _chunk(text: str, card_id: str, size: int = 400) -> list[Chunk]:
    """Chunk text, keeping card_id; evidence id = <card_id>#c<n>."""
    words = text.split()
    out: list[Chunk] = []
    for n, i in enumerate(range(0, len(words), size)):
        chunk_text = " ".join(words[i : i + size])
        out.append(Chunk(id=f"{card_id}#c{n}", card_id=card_id, text=chunk_text, chunk_index=n))
    return out


def create_app(settings: Settings | None = None, store: Store | None = None) -> FastAPI:
    s = settings or load_settings()
    st = store or Store(s.snapshot_path, s.dedupe_threshold)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(title="m6i-ingestion", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, object]:
        return {"status": "ready", "stub_mode": s.stub_mode}

    # A plain def runs in FastAPI's thread pool, so /health keeps answering during a big batch
    # (as async it blocked the event loop and the liveness probe restarted the pod mid-ingest).
    @app.post("/ingest", response_model=IngestOut)
    def ingest(body: IngestIn) -> IngestOut:
        ingested = 0
        deduped = 0
        new_cards: list[IdeaCard] = []
        new_chunks: list[Chunk] = []

        for item in body.items:
            url = str(item.get("url", ""))
            name = str(item.get("name", ""))
            summary = str(item.get("summary", "")) or str(item.get("text", ""))
            if not url or not name:
                deduped += 1
                continue
            if url in st.urls or st.near_dup(name):
                deduped += 1
                continue

            card_id = _stable_id(url, name)
            card = IdeaCard(
                id=card_id, name=name, summary=summary,
                source=str(item.get("source", "unknown")), url=url,
                fetched_at=datetime.now(UTC).isoformat(),
                text=summary,
            )
            st.cards.append(card)
            st.urls.add(url)
            st.names.append(name)
            new_cards.append(card)
            new_chunks.extend(_chunk(summary, card_id))
            ingested += 1

        st.chunks.extend(new_chunks)
        st.save()
        return IngestOut(ingested=ingested, deduped=deduped, cards=new_cards, chunks=new_chunks)

    @app.get("/cards")
    def cards() -> list[IdeaCard]:
        return st.cards

    @app.get("/chunks")
    def chunks() -> list[Chunk]:
        return st.chunks

    return app


app = create_app()
