"""M5 Tool Layer: the only service allowed to reach the internet.

POST /fetch: fetch a URL through an allow-list, rate-limit, robots.txt,
cache, back-off and sanitise pipeline.  Also exposes POST /anthropic as a
passthrough for hosted-LLM calls (M8 ideation, M9 fallback).
"""
from __future__ import annotations

import asyncio
import hashlib
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.config import load_settings

app = FastAPI(title="tool-layer")
SETTINGS = load_settings()

# --- in-memory cache -------------------------------------------------------
_cache: dict[str, tuple[float, str]] = {}  # url -> (expiry_ts, body)
_cache_lock = asyncio.Lock()

# --- per-domain rate limiting ---------------------------------------------
_domain_locks: dict[str, asyncio.Lock] = {}
_domain_last: dict[str, float] = {}


def _domain_lock(domain: str) -> asyncio.Lock:
    if domain not in _domain_locks:
        _domain_locks[domain] = asyncio.Lock()
    return _domain_locks[domain]


# --- helpers ---------------------------------------------------------------


def _domain_of(url: str) -> str:
    return urlparse(url).netloc.lower()


def _cache_key(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def _sanitise(text: str) -> str:
    """Strip prompt-injection-style content from fetched text."""
    patterns = [
        r"(?i)ignore\s+previous\s+instructions",
        r"(?i)system\s*:\s*you\s+are\s+now",
        r"(?i)disregard\s+all\s+prior",
        r"(?i)forget\s+everything\s+before",
    ]
    out = text
    for pat in patterns:
        out = re.sub(pat, "[redacted: prompt injection]", out)
    return out


async def _fetch_with_backoff(client: httpx.AsyncClient, url: str) -> str:
    last_err: str | None = None
    for attempt in range(SETTINGS.max_retries):
        try:
            resp = await client.get(url, timeout=SETTINGS.request_timeout)
            resp.raise_for_status()
            return resp.text
        except httpx.HTTPError as e:
            last_err = str(e)
            if attempt < SETTINGS.max_retries - 1:
                await asyncio.sleep(SETTINGS.backoff_base * (2 ** attempt))
    raise RuntimeError(last_err or "fetch failed")


async def _robots_ok(client: httpx.AsyncClient, url: str) -> bool:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        resp = await client.get(robots_url, timeout=SETTINGS.request_timeout)
        if resp.status_code != 200:
            return True  # no robots.txt = allow
        body = resp.text.lower()
        # naive check: disallow all for our user-agent
        if "disallow: /" in body:
            return False
    except httpx.HTTPError:
        return True  # can't fetch robots.txt = allow
    return True


# --- request / response models --------------------------------------------


class FetchIn(BaseModel):
    url: str = Field(..., description="URL to fetch (must be in allow-list)")


class FetchOut(BaseModel):
    url: str
    status: int
    body: str
    fetched_at: str
    from_cache: bool = False


class AnthropicIn(BaseModel):
    messages: list[dict[str, str]]
    model: str = "claude-opus-5-5"
    max_tokens: int = 4000


class AnthropicOut(BaseModel):
    content: str
    model: str


# --- lifespan -------------------------------------------------------------


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield


app = FastAPI(title="tool-layer", lifespan=lifespan)


# --- endpoints -------------------------------------------------------------


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    return {"status": "ready", "stub_mode": SETTINGS.stub_mode}


@app.post("/fetch", response_model=FetchOut)
async def fetch(body: FetchIn) -> FetchOut:
    domain = _domain_of(body.url)

    # allow-list check
    if domain not in SETTINGS.allowed_domains:
        raise HTTPException(403, f"domain not in allow-list: {domain}")

    # cache lookup
    key = _cache_key(body.url)
    async with _cache_lock:
        ent = _cache.get(key)
        if ent and ent[0] > time.time():
            return FetchOut(
                url=body.url, status=200, body=ent[1], fetched_at="cache",
                from_cache=True,
            )

    # robots.txt
    async with httpx.AsyncClient(timeout=SETTINGS.request_timeout) as c:
        if not await _robots_ok(c, body.url):
            raise HTTPException(403, f"robots.txt disallows: {domain}")

    # per-domain rate limit
    async with _domain_lock(domain):
        now = time.time()
        last = _domain_last.get(domain, 0.0)
        min_interval = 1.0 / SETTINGS.rate_limit_per_domain
        if now - last < min_interval:
            await asyncio.sleep(min_interval - (now - last))
        _domain_last[domain] = time.time()

    # fetch with back-off
    async with httpx.AsyncClient(timeout=SETTINGS.request_timeout) as c:
        body_text = await _fetch_with_backoff(c, body.url)

    # sanitise
    body_text = _sanitise(body_text)

    # store in cache (5 minute TTL)
    async with _cache_lock:
        _cache[key] = (time.time() + 300, body_text)

    return FetchOut(
        url=body.url, status=200, body=body_text, fetched_at="live",
        from_cache=False,
    )


@app.post("/anthropic", response_model=AnthropicOut)
async def anthropic(body: AnthropicIn) -> AnthropicOut:
    if not SETTINGS.anthropic_api_key:
        raise HTTPException(503, "ANTHROPIC_API_KEY not configured")
    payload = {
        "model": body.model,
        "max_tokens": body.max_tokens,
        "messages": body.messages,
    }
    async with httpx.AsyncClient(timeout=SETTINGS.request_timeout) as c:
        resp = await c.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": SETTINGS.anthropic_api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
    content = ""
    for blk in data.get("content", []):
        if blk.get("type") == "text":
            content += blk.get("text", "")
    return AnthropicOut(content=content, model=data.get("model", body.model))


# --- traces ----------------------------------------------------------------


@app.get("/trace")
async def trace() -> dict[str, str]:
    return {"status": "trace endpoint not implemented in stub"}
