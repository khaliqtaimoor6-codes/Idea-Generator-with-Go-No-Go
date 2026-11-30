"""M6 Knowledge Base (KB): hybrid search service.

POST /search  -> hybrid keyword + vector search with reranking, filtered by
                 niche/sources/since, returns evidence items with cost/pages.
GET  /stats   -> KB statistics for M13 drift report.

Runs in STUB_MODE=true returning fixtures so Taimoor's orchestrator is never
blocked; full real implementation indexes Qdrant vectors + Postgres FTS.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI

from contracts import EvidenceItem, SearchRequest, SearchResponse
from src.config import load_settings

app = FastAPI(title="m6-kb")
SETTINGS = load_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield


app = FastAPI(title="m6-kb", lifespan=lifespan)


# --- stub fixtures -----------------------------------------------------------


FIXTURE_ITEMS: list[EvidenceItem] = [
    EvidenceItem(
        evidence_id="card_8f21#c2",
        card_id="card_8f21",
        quote="Finding a study partner is hard",
        source="hackernews",
        url="https://news.ycombinator.com/item?id=1",
        retrieved_at="2026-11-28T10:00:00Z",
    ),
    EvidenceItem(
        evidence_id="card_77a1#c0",
        card_id="card_77a1",
        quote="Timetable matching is a recurring student pain point",
        source="github",
        url="https://github.com/example/study-partner-issue/1",
        retrieved_at="2026-11-28T09:00:00Z",
    ),
    EvidenceItem(
        evidence_id="card_33b4#c1",
        card_id="card_33b4",
        quote="Students want to find others in the same course",
        source="producthunt",
        url="https://producthunt.com/posts/study-partner-match",
        retrieved_at="2026-11-28T08:00:00Z",
    ),
    EvidenceItem(
        evidence_id="card_99e2#c0",
        card_id="card_99e2",
        quote="No tool matches study partners by timetable",
        source="reddit",
        url="https://www.reddit.com/r/entrepreneur/comments/xyz",
        retrieved_at="2026-11-28T07:00:00Z",
    ),
]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    return {"status": "ready", "stub_mode": SETTINGS.stub_mode}


@app.post("/search", response_model=SearchResponse)
def search(req: SearchRequest) -> SearchResponse:
    if SETTINGS.stub_mode:
        items = list(FIXTURE_ITEMS)
        if req.sources:
            items = [i for i in items if i.source in req.sources]
        return SearchResponse(items=items, cost_usd=0.0, pages_fetched=0)
    # Real implementation: Postgres FTS + Qdrant vector search with reranker.
    raise NotImplementedError("KB search not implemented yet")


@app.get("/stats")
def stats() -> dict[str, Any]:
    if SETTINGS.stub_mode:
        return {
            "cards": 1620,
            "sources": {"hackernews": 700, "github": 600, "producthunt": 320},
            "freshness_days": 2,
            "niche_coverage": {"edtech": 140, "devtools": 210},
            "last_ingestion": datetime.now(UTC).isoformat(),
        }
    # Real implementation: aggregate from Postgres.
    raise NotImplementedError("KB stats not implemented yet")


@app.get("/ingest-runs")
def ingest_runs() -> list[dict[str, Any]]:
    """Recent ingestion runs for M13 drift reporting."""
    return []
