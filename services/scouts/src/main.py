"""M4 Scout agents: fetch public idea sources through M5 Tool Layer.

Sources:
  - Hacker News Firebase API (top stories)
  - GitHub REST API (search repositories)
  - Reddit JSON (r/entrepreneur hot)

Each source is fetched independently through M5 /fetch; one source failing
does not block the others.  Runs as a CronJob and on demand.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI
from pydantic import BaseModel

from src.config import load_settings

app = FastAPI(title="scouts")
SETTINGS = load_settings()


class SourceResult(BaseModel):
    source: str
    items: list[dict[str, Any]]
    error: str | None = None


class ScoutIn(BaseModel):
    sources: list[str] | None = None  # subset of sources to run


class ScoutOut(BaseModel):
    results: list[SourceResult]
    fetched_at: str


# --- source fetchers --------------------------------------------------------


async def _fetch_json(client: httpx.AsyncClient, url: str) -> Any:
    resp = await client.post(
        f"{SETTINGS.tools_url}/fetch",
        json={"url": url},
        timeout=SETTINGS.request_timeout if hasattr(SETTINGS, "request_timeout") else 30.0,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"M5 /fetch returned {resp.status_code}: {resp.text}")
    data = resp.json()
    return data.get("body", "")


async def _fetch_hn(client: httpx.AsyncClient, limit: int = 10) -> list[dict[str, Any]]:
    """Fetch top HN stories via Firebase API."""
    body = await _fetch_json(
        client, "https://hacker-news.firebaseio.com/v0/topstories.json"
    )
    ids = json.loads(body) if isinstance(body, str) else body
    items: list[dict[str, Any]] = []
    for iid in ids[:limit]:
        try:
            item_body = await _fetch_json(
                client,
                f"https://hacker-news.firebaseio.com/v0/item/{iid}.json",
            )
            item = json.loads(item_body) if isinstance(item_body, str) else item_body
            if item and item.get("title"):
                items.append(
                    {
                        "title": item.get("title", ""),
                        "url": item.get("url", ""),
                        "source": "hackernews",
                        "score": item.get("score", 0),
                        "by": item.get("by", ""),
                    }
                )
        except Exception:
            continue
    return items


async def _fetch_github(client: httpx.AsyncClient, limit: int = 10) -> list[dict[str, Any]]:
    """Search GitHub for startup repositories."""
    body = await _fetch_json(
        client,
        "https://api.github.com/search/repositories?q=startup+tool&sort=updated&order=desc"
        f"&per_page={limit}",
    )
    data = json.loads(body) if isinstance(body, str) else body
    items: list[dict[str, Any]] = []
    for repo in data.get("items", []):
        items.append(
            {
                "title": repo.get("full_name", ""),
                "url": repo.get("html_url", ""),
                "source": "github",
                "score": repo.get("stargazers_count", 0),
                "by": repo.get("owner", {}).get("login", ""),
            }
        )
    return items


async def _fetch_reddit(client: httpx.AsyncClient, limit: int = 10) -> list[dict[str, Any]]:
    """Fetch hot posts from r/entrepreneur via Reddit JSON."""
    body = await _fetch_json(
        client,
        f"https://www.reddit.com/r/entrepreneur/hot.json?limit={limit}",
    )
    data = json.loads(body) if isinstance(body, str) else body
    items: list[dict[str, Any]] = []
    for child in data.get("data", {}).get("children", []):
        post = child.get("data", {})
        items.append(
            {
                "title": post.get("title", ""),
                "url": post.get("url", ""),
                "source": "reddit",
                "score": post.get("score", 0),
                "by": post.get("author", ""),
            }
        )
    return items


SOURCE_FETCHERS: dict[str, Any] = {
    "hackernews": _fetch_hn,
    "github": _fetch_github,
    "reddit": _fetch_reddit,
}


# --- lifespan -------------------------------------------------------------


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield


app = FastAPI(title="scouts", lifespan=lifespan)


# --- endpoints -------------------------------------------------------------


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    return {"status": "ready", "stub_mode": SETTINGS.stub_mode}


@app.post("/scout", response_model=ScoutOut)
async def scout(body: ScoutIn) -> ScoutOut:
    sources = body.sources or list(SOURCE_FETCHERS.keys())
    results: list[SourceResult] = []

    async def _one(name: str) -> None:
        fn = SOURCE_FETCHERS.get(name)
        if fn is None:
            results.append(
                SourceResult(source=name, items=[], error=f"unknown source: {name}")
            )
            return
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                items = await fn(client)
            results.append(SourceResult(source=name, items=items, error=None))
        except Exception as e:  # per-source failure, never blocks others
            results.append(SourceResult(source=name, items=[], error=str(e)[:200]))

    await asyncio.gather(*(_one(s) for s in sources))

    return ScoutOut(results=results, fetched_at=str(time.time()))
