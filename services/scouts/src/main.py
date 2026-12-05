"""M4 Scout agents: fetch public idea sources through M5 Tool Layer.

Each item is shaped for M6i ingestion: {name, summary, url, source}.
No usernames or private data. Sources support paging so we can reach 1,500 cards.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import quote_plus

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, Field

from src.config import Settings, load_settings


class SourceResult(BaseModel):
    source: str
    items: list[dict[str, Any]]
    error: str | None = None


class ScoutIn(BaseModel):
    sources: list[str] | None = None
    # Set for an on-demand scout about one idea: each source uses its search API instead of its feed.
    query: str | None = Field(default=None, max_length=200)
    pages: int = Field(default=1, ge=1, le=20)
    per_page: int = Field(default=100, ge=1, le=100)


class ScoutOut(BaseModel):
    results: list[SourceResult]
    fetched_at: str


def _item(name: str, summary: str, url: str, source: str) -> dict[str, str]:
    """Shape consumed by M6i ingestion (contracts.IdeaCard fields)."""
    return {"name": name[:200], "summary": summary[:1000], "url": url, "source": source}


async def _fetch_json(client: httpx.AsyncClient, s: Settings, url: str) -> Any:
    resp = await client.post(f"{s.tools_url}/fetch", json={"url": url}, timeout=s.request_timeout)
    if resp.status_code >= 400:
        raise RuntimeError(f"M5 /fetch returned {resp.status_code}")
    data = resp.json()
    body = data.get("body", "")
    return json.loads(body) if isinstance(body, str) else body


async def _fetch_hn(client: httpx.AsyncClient, s: Settings, body: ScoutIn) -> list[dict[str, str]]:
    """Hacker News Firebase API, paged through topstories; with a query, HN's Algolia search API."""
    if body.query:
        # optionalWords: a story need not contain every word; ones matching more of them rank higher
        q = quote_plus(body.query)
        data = await _fetch_json(client, s, "https://hn.algolia.com/api/v1/search?tags=story"
                                 f"&hitsPerPage={body.per_page}&query={q}&optionalWords={q}")
        hits = data.get("hits", []) if isinstance(data, dict) else []
        return [_item(h["title"], (h.get("story_text") or h["title"])[:1000],
                      h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                      "hackernews") for h in hits if h.get("title")]
    ids = await _fetch_json(client, s, "https://hacker-news.firebaseio.com/v0/topstories.json")
    out: list[dict[str, str]] = []
    start = 0
    for _ in range(body.pages):
        page = ids[start : start + body.per_page]
        if not page:
            break
        for iid in page:
            try:
                it = await _fetch_json(client, s, f"https://hacker-news.firebaseio.com/v0/item/{iid}.json")
                if it and it.get("title"):
                    url = it.get("url", f"https://news.ycombinator.com/item?id={iid}")
                    out.append(_item(it["title"], it.get("text", it["title"])[:1000], url, "hackernews"))
            except Exception:
                continue
        start += body.per_page
    return out


async def _fetch_github(client: httpx.AsyncClient, s: Settings, body: ScoutIn) -> list[dict[str, str]]:
    """GitHub REST search with page parameter."""
    out: list[dict[str, str]] = []
    for page in range(1, body.pages + 1):
        # any of the words, best match first (GitHub ANDs plain words, which finds nothing for 5 of them)
        q = quote_plus(" OR ".join(body.query.split())) if body.query else "startup+tool"
        order = "" if body.query else "&sort=updated&order=desc"  # a query is ranked by relevance
        url = f"https://api.github.com/search/repositories?q={q}{order}&per_page={body.per_page}&page={page}"
        data = await _fetch_json(client, s, url)
        repos = data.get("items", []) if isinstance(data, dict) else []
        for repo in repos:
            out.append(_item(repo.get("full_name", ""),
                             (repo.get("description") or repo.get("full_name", ""))[:1000],
                             repo.get("html_url", ""), "github"))
        if not repos:
            break
    return out


async def _fetch_stackexchange(client: httpx.AsyncClient, s: Settings, body: ScoutIn) -> list[dict[str, str]]:
    """StackExchange official API (permits crawling) with page-based paging."""
    out: list[dict[str, str]] = []
    for page in range(1, body.pages + 1):
        # softwarerecs has real "what software exists for X" questions; the
        # stackoverflow "startup" tag means app start-up errors, not new ventures.
        url = (
            "https://api.stackexchange.com/2.3/questions?order=desc&sort=activity"
            f"&site=softwarerecs&pagesize={body.per_page}&page={page}"
        )
        if body.query:  # relevance search over the same site
            url = ("https://api.stackexchange.com/2.3/search/advanced?order=desc&sort=relevance"
                   f"&q={quote_plus(' '.join(body.query.split()[:2]))}&site=softwarerecs"
                   f"&pagesize={body.per_page}&page={page}")  # its search ANDs words: the 2 most specific
        data = await _fetch_json(client, s, url)
        items = data.get("items", []) if isinstance(data, dict) else []
        for q in items:
            out.append(_item(q.get("title", ""), (q.get("body") or q.get("title", ""))[:1000],
                             q.get("link", ""), "stackexchange"))
        if not items or not data.get("has_more"):
            break
    return out


FETCHERS: dict[str, Any] = {
    "hackernews": _fetch_hn,
    "github": _fetch_github,
    "stackexchange": _fetch_stackexchange,
}


def create_app(settings: Settings | None = None,
               transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    s = settings or load_settings()
    client = httpx.AsyncClient(timeout=60.0, transport=transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(title="scouts", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, object]:
        return {"status": "ready", "stub_mode": s.stub_mode}

    @app.post("/scout", response_model=ScoutOut)
    async def scout(body: ScoutIn) -> ScoutOut:
        sources = body.sources or list(FETCHERS.keys())
        results: list[SourceResult] = []

        async def one(name: str) -> None:
            fn = FETCHERS.get(name)
            if fn is None:
                results.append(SourceResult(source=name, items=[], error=f"unknown source: {name}"))
                return
            try:
                results.append(SourceResult(source=name, items=await fn(client, s, body)))
            except Exception as e:
                results.append(SourceResult(source=name, items=[], error=str(e)[:200]))

        await asyncio.gather(*(one(n) for n in sources))
        return ScoutOut(results=results, fetched_at=str(time.time()))

    return app


app = create_app()
