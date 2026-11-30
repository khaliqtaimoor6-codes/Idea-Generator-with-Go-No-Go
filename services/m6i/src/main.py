"""M6i Ingestion: turn fetched items into idea cards.

Pipeline per fetched item:
  1. dedupe by URL (exact) and near-duplicate name (SequenceMatcher >= threshold)
  2. chunk keeping card_id
  3. embed + index into KB (stub in this version)
Runs as a CronJob and on demand via POST /ingest.
"""
from __future__ import annotations

import difflib
import hashlib
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel

from src.config import load_settings

app = FastAPI(title="m6i-ingestion")
SETTINGS = load_settings()


class Card(BaseModel):
    id: str
    name: str
    summary: str
    source: str
    url: str
    fetched_at: str


class Chunk(BaseModel):
    id: str
    card_id: str
    text: str
    chunk_index: int


class IngestIn(BaseModel):
    items: list[dict[str, Any]]


class IngestOut(BaseModel):
    ingested: int
    deduped: int
    cards: list[Card]
    chunks: list[Chunk]


# --- state ----------------------------------------------------------------------
_ingested_cards: list[Card] = []
_ingested_chunks: list[Chunk] = []
_seen_urls: set[str] = set()
_seen_names: list[str] = []


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield


app = FastAPI(title="m6i-ingestion", lifespan=lifespan)


# --- helpers --------------------------------------------------------------------


def _stable_id(url: str, name: str) -> str:
    return hashlib.sha256(f"{url}|{name}".encode()).hexdigest()[:16]


def _near_dup(name: str) -> bool:
    for seen in _seen_names:
        if difflib.SequenceMatcher(None, name, seen).ratio() >= SETTINGS.dedupe_threshold:
            return True
    return False


def _chunk(text: str, card_id: str, size: int = 400) -> list[Chunk]:
    chunks: list[Chunk] = []
    words = text.split()
    for i in range(0, len(words), size):
        chunk_text = " ".join(words[i : i + size])
        cid = hashlib.sha256(f"{card_id}|{i}".encode()).hexdigest()[:12]
        chunks.append(Chunk(id=cid, card_id=card_id, text=chunk_text, chunk_index=i // size))
    return chunks


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    return {"status": "ready", "stub_mode": SETTINGS.stub_mode}


@app.post("/ingest", response_model=IngestOut)
async def ingest(body: IngestIn) -> IngestOut:
    ingested = 0
    deduped = 0
    new_cards: list[Card] = []
    new_chunks: list[Chunk] = []

    for item in body.items:
            url = item.get("url", "")
            name = item.get("name", "")
            summary = item.get("summary", "")

            if not url or not name:
                deduped += 1
                continue

            if url in _seen_urls:
                deduped += 1
                continue

            if _near_dup(name):
                deduped += 1
                continue

            card_id = _stable_id(url, name)
            card = Card(
                id=card_id,
                name=name,
                summary=summary,
                source=item.get("source", "unknown"),
                url=url,
                fetched_at=str(time.time()),
            )
            _ingested_cards.append(card)
            _seen_urls.add(url)
            _seen_names.append(name)
            new_cards.append(card)
            new_chunks.extend(_chunk(summary, card_id))
            ingested += 1

    _ingested_chunks.extend(new_chunks)

    return IngestOut(
        ingested=ingested,
        deduped=deduped,
        cards=new_cards,
        chunks=new_chunks,
    )


@app.get("/cards")
def cards() -> list[Card]:
    return _ingested_cards
