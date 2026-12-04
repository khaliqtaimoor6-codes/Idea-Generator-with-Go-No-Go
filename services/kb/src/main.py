"""M6 Knowledge Base: POST /search and GET /stats.

Stub mode returns fixtures; real mode runs hybrid retrieval (keyword + vector,
RRF fusion, rerank) over the indexed card snapshot via the Qdrant REST API.
"""
from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, Field

from contracts import EvidenceItem, SearchRequest, SearchResponse, TraceRecord
from src.config import Settings, load_settings
from src.search import Backend, HybridBackend

app = FastAPI(title="kb")
SETTINGS = load_settings()


class StatsResponse(BaseModel):
    cards: int = Field(ge=0)
    sources: dict[str, int] = {}
    freshness_days: int = Field(ge=0)
    niche_coverage: dict[str, int] = {}
    last_ingestion: str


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
        source="hackernews",
        url="https://news.ycombinator.com/item?id=2",
        retrieved_at="2026-11-28T08:00:00Z",
    ),
    EvidenceItem(
        evidence_id="card_99e2#c0",
        card_id="card_99e2",
        quote="No tool matches study partners by timetable",
        source="producthunt",
        url="https://producthunt.com/posts/study-partner-match",
        retrieved_at="2026-11-28T07:00:00Z",
    ),
]


def create_app(
    settings: Settings | None = None,
    backend: Backend | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    s = settings or load_settings()
    client = httpx.AsyncClient(timeout=s.request_timeout, transport=transport)
    # Only load the real backend (and its embedding model) outside stub mode.
    if backend is not None:
        be: Backend = backend
    elif s.stub_mode:
        be = None  # type: ignore[assignment]
    else:
        be = HybridBackend(
            qdrant_url=s.qdrant_url, collection=s.collection, client=client,
            snapshot=Path(s.snapshot_path) if s.snapshot_path else None,
            embedding_model=s.embedding_model,
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(title="kb", lifespan=lifespan)

    async def trace(tool: str, req: SearchRequest, res: SearchResponse) -> None:
        rec = TraceRecord(
            run_id="kb-search", step_id=1, agent="kb", kind="tool_call", tool=tool,
            input=req.query[:300], output=f"{len(res.items)} items",
            ts=datetime.now(UTC).isoformat(),
        )
        sys.stdout.write(rec.model_dump_json() + "\n")
        if s.agentops_url:
            try:
                await client.post(f"{s.agentops_url}/trace", json=rec.model_dump(mode="json"))
            except httpx.HTTPError:
                pass

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, object]:
        return {"status": "ready", "stub_mode": s.stub_mode}

    @app.post("/search", response_model=SearchResponse)
    async def search(req: SearchRequest) -> SearchResponse:
        if s.stub_mode:
            items = list(FIXTURE_ITEMS)
            if req.sources:
                items = [i for i in items if i.source in req.sources]
            if req.niche:
                items = items[: max(1, len(items) // 2)]
            res = SearchResponse(items=items, cost_usd=0.0, pages_fetched=0)
        else:
            res = await be.search(req)
        await trace("hybrid_search", req, res)
        return res

    @app.get("/stats", response_model=StatsResponse)
    def stats() -> StatsResponse:
        if s.stub_mode:
            return StatsResponse(
                cards=1620, sources={"hackernews": 700, "github": 600, "producthunt": 320},
                freshness_days=2, niche_coverage={"edtech": 140, "devtools": 210},
                last_ingestion="2026-11-28T06:00:00Z",
            )
        return StatsResponse(**be.stats())

    return app


app = create_app()
