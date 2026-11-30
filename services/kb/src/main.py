"""M6 Knowledge Base stub: POST /search and GET /stats return fixtures when STUB_MODE=true."""
from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel, Field

from contracts import EvidenceItem, SearchRequest, SearchResponse
from src.config import load_settings

app = FastAPI(title="kb-stub")
SETTINGS = load_settings()


class StatsResponse(BaseModel):
    cards: int = Field(ge=0)
    sources: dict[str, int] = {}
    freshness_days: int = Field(ge=0)
    niche_coverage: dict[str, int] = {}
    last_ingestion: str


# ~4 cards from 2+ platforms so the evidence gate (3+ sources on 2+ platforms) can pass.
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
        if req.niche:
            items = items[: max(1, len(items) // 2)]
        return SearchResponse(items=items, cost_usd=0.0, pages_fetched=0)
    # Real implementation: hybrid search (keyword + vector) with rerank over the KB.
    raise NotImplementedError("KB search not implemented yet")


@app.get("/stats", response_model=StatsResponse)
def stats() -> StatsResponse:
    if SETTINGS.stub_mode:
        return StatsResponse(
            cards=1620,
            sources={"hackernews": 700, "github": 600, "producthunt": 320},
            freshness_days=2,
            niche_coverage={"edtech": 140, "devtools": 210},
            last_ingestion="2026-11-28T06:00:00Z",
        )
    # Real implementation: aggregate real KB stats.
    raise NotImplementedError("KB stats not implemented yet")
