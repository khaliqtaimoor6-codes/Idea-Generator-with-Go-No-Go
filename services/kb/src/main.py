"""M6 Knowledge Base: POST /search and GET /stats.

Stub mode returns fixtures; real mode runs hybrid retrieval (keyword + vector,
RRF fusion, rerank) over the indexed card snapshot via the Qdrant REST API.
"""
from __future__ import annotations

import asyncio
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
    vector_indexed: int = 0  # chunks embedded into Qdrant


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


STOP = set("""a an and the for of to in on with that this which who whom from by as at or is are be can will
it its
their they them so into using use used make makes help helps let lets via app apps tool tools platform system
website web site service based simple small new students student university people user users your you our we
build builds automatically automatic matches match find finds where what when goes same like
also more most any all each every other some way ways tracks track lets allows without general purpose
working single one shows checks lists please first only end high long next large real""".split())


def search_terms(text: str, df: dict[str, int], n_docs: int, n: int = 5) -> str:
    """The words to search the web with for this idea: specific (rare among the cards we already have) and
    early in the text, where ideas name their product ("offline ocr lecture", "shared household expense").
    The scouts treat them as any-of, so each site ranks results by how many of them match."""
    words: list[str] = []
    for w in text.replace("-", " ").replace("/", " ").split():
        w = w.strip(".,;:!?()\"'").lower()
        if len(w) > 2 and w.isalpha() and w not in STOP and w not in words:
            words.append(w)
    score = {w: 5 * df.get(w, 0) / max(1, n_docs) + i / len(words) for i, w in enumerate(words)}
    keep = set(sorted(words, key=score.__getitem__)[:n])
    return " ".join(w for w in words if w in keep)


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

    async def keep_index(hb: HybridBackend) -> None:
        """Embed the snapshot into Qdrant at start and again whenever M6i writes a new one."""
        while True:
            try:
                if hb.refresh() or not hb.indexed:
                    n = await hb.index()
                    print(f"kb: indexed {n} chunks into Qdrant", flush=True)
            except Exception as e:  # noqa: BLE001  (keep serving keyword search; retry next round)
                print(f"kb: indexing failed, retrying: {type(e).__name__}: {e}", flush=True)
            await asyncio.sleep(s.index_interval)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        task = None
        if not s.stub_mode and isinstance(be, HybridBackend) and s.index_interval > 0:
            task = asyncio.create_task(keep_index(be))
        yield
        if task:
            task.cancel()
        await client.aclose()

    app = FastAPI(title="kb", lifespan=lifespan)
    deep_lock = asyncio.Lock()

    async def deep_scout(hb: HybridBackend, query: str) -> int:
        """Scout the web for this idea (M4 via M5), ingest it (M6i) and embed the new chunks.
        Returns the number of source searches made, which M3 counts against the page budget."""
        terms = search_terms(query, hb.doc_freq(), len(hb.cards))
        if not terms:
            return 0
        async with deep_lock:
            res = await client.post(f"{s.scouts_url}/scout", timeout=120,
                                    json={"query": terms, "per_page": s.deep_per_source})
            res.raise_for_status()
            results = res.json()["results"]
            items = [i for r in results for i in r["items"]]
            if items:
                ing = await client.post(f"{s.m6i_url}/ingest", json={"items": items}, timeout=120)
                ing.raise_for_status()
                hb.refresh()
                await hb.index()
            print(f"kb: deep search {terms!r}: {len(items)} items from {len(results)} sources", flush=True)
            return len(results)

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
            pages = 0
            if req.deep and s.scouts_url and s.m6i_url and isinstance(be, HybridBackend):
                try:
                    pages = await deep_scout(be, req.query)
                except (httpx.HTTPError, KeyError, ValueError) as e:  # still answer from what is indexed
                    print(f"kb: deep search failed: {type(e).__name__}: {e}", flush=True)
            res = await be.search(req)
            res = res.model_copy(update={"pages_fetched": res.pages_fetched + pages})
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
