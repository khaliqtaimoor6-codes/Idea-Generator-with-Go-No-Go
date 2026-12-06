"""M5 Tool Layer: the only service allowed to reach the internet.

POST /fetch: allow-list, rate-limit, robots.txt, cache, back-off, sanitise.
/anthropic/{path}: raw passthrough for the Anthropic SDK (M8, M9 fallback).
/openai/{path}: raw passthrough for any OpenAI-compatible provider (Groq, Gemini, OpenRouter).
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
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from protego import Protego
from pydantic import BaseModel, Field

from src.config import Settings, load_settings

_cache: dict[str, tuple[float, str]] = {}
_cache_lock = asyncio.Lock()
_domain_locks: dict[str, asyncio.Lock] = {}
_domain_last: dict[str, float] = {}


def _domain_lock(domain: str) -> asyncio.Lock:
    if domain not in _domain_locks:
        _domain_locks[domain] = asyncio.Lock()
    return _domain_locks[domain]


def _domain_of(url: str) -> str:
    return urlparse(url).netloc.lower()


def _cache_key(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


SANITISE_PATTERNS = [
    r"(?i)ignore\s+(?:all\s+|any\s+|the\s+)?previous\s+instructions",
    r"(?i)disregard\s+(?:all\s+)?(?:previous|prior)\s+instructions",
    r"(?i)forget\s+(?:everything|all)\s+(?:before|above)",
    r"(?i)system\s*:\s*you\s+are\s+now",
    r"(?i)override\s+(?:the\s+)?rubric",
    r"(?i)set\s+the\s+verdict\s+to",
    r"(?is)<script.*?</script>",
]


def _sanitise(text: str) -> str:
    out = text
    for pat in SANITISE_PATTERNS:
        out = re.sub(pat, "[redacted: prompt injection]", out)
    return out


async def _fetch_with_backoff(client: httpx.AsyncClient, url: str, s: Settings) -> httpx.Response:
    """Retry only 5xx / network errors; 4xx (e.g. 404) is returned immediately."""
    last: httpx.Response | None = None
    for attempt in range(s.max_retries + 1):
        try:
            resp = await client.get(url, headers={"User-Agent": s.user_agent})
            if resp.status_code < 500:
                return resp
            last = resp
        except httpx.HTTPError:
            if attempt == s.max_retries:
                raise
        if attempt < s.max_retries:
            await asyncio.sleep(s.backoff_base * (2**attempt))
    assert last is not None
    return last


async def _robots_ok(client: httpx.AsyncClient, url: str, s: Settings) -> bool:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        resp = await client.get(robots_url, headers={"User-Agent": s.user_agent})
    except httpx.HTTPError:
        return True
    if resp.status_code >= 400:
        return True
    # Protego handles wildcard paths and group precedence; HN's API is allowed.
    return Protego.parse(resp.text).can_fetch(url, s.user_agent)


class FetchIn(BaseModel):
    url: str = Field(..., description="URL to fetch (must be in allow-list)")


class FetchOut(BaseModel):
    url: str
    status: int
    body: str
    fetched_at: str
    from_cache: bool = False


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield


def create_app(
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    s = settings or load_settings()
    client = httpx.AsyncClient(timeout=s.request_timeout, transport=transport)

    @asynccontextmanager
    async def app_lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(title="tool-layer", lifespan=app_lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, object]:
        return {"status": "ready", "stub_mode": s.stub_mode}

    @app.post("/fetch", response_model=FetchOut)
    async def fetch(body: FetchIn) -> FetchOut:
        domain = _domain_of(body.url)
        if domain not in s.allowed_domains:
            raise HTTPException(403, f"domain not in allow-list: {domain}")

        key = _cache_key(body.url)
        async with _cache_lock:
            ent = _cache.get(key)
            if ent and ent[0] > time.time():
                return FetchOut(url=body.url, status=200, body=ent[1],
                                fetched_at="cache", from_cache=True)

        if not await _robots_ok(client, body.url, s):
            raise HTTPException(403, f"robots.txt disallows: {body.url}")

        async with _domain_lock(domain):
            now = time.time()
            last = _domain_last.get(domain, 0.0)
            min_interval = 1.0 / s.rate_limit_per_domain
            if now - last < min_interval:
                await asyncio.sleep(min_interval - (now - last))
            _domain_last[domain] = time.time()

        resp = await _fetch_with_backoff(client, body.url, s)
        if resp.status_code >= 400:
            raise HTTPException(resp.status_code, f"upstream returned {resp.status_code}")

        text = _sanitise(resp.text)
        async with _cache_lock:
            _cache[key] = (time.time() + 300, text)
        return FetchOut(url=body.url, status=resp.status_code, body=text,
                        fetched_at="live", from_cache=False)

    @app.api_route("/anthropic/{path:path}", methods=["POST", "GET", "PUT", "DELETE", "PATCH"])
    async def anthropic_passthrough(path: str, request: Request) -> Response:
        """Forward the SDK request unchanged to api.anthropic.com and return the raw response."""
        if not s.anthropic_api_key:
            raise HTTPException(503, "ANTHROPIC_API_KEY not configured")
        target = f"https://api.anthropic.com/{path}"
        if request.url.query:
            target += f"?{request.url.query}"
        headers = {
            k: v for k, v in request.headers.items()
            if k.lower() not in ("host", "content-length", "accept-encoding")
        }
        headers["x-api-key"] = s.anthropic_api_key
        headers["User-Agent"] = s.user_agent
        body = await request.body()
        resp = await client.request(
            request.method, target, headers=headers, content=body, timeout=s.anthropic_timeout
        )
        return Response(content=resp.content, status_code=resp.status_code,
                        media_type=resp.headers.get("content-type"))

    @app.api_route("/anthropic", methods=["POST", "GET"])
    async def anthropic_root(request: Request) -> Response:
        return await anthropic_passthrough("v1/messages", request)

    @app.api_route("/openai/{path:path}", methods=["POST", "GET", "PUT", "DELETE", "PATCH"])
    async def openai_passthrough(path: str, request: Request) -> Response:
        """Forward the request unchanged to OPENAI_BASE_URL/{path} with the provider key.

        One route covers Groq, Gemini, OpenRouter and any other OpenAI-compatible API; only the
        base URL and key change. The host must be in the allow-list, like /fetch."""
        host = _domain_of(s.openai_base_url) if s.openai_base_url else ""
        if not s.openai_api_key or not host:
            raise HTTPException(503, "OPENAI_API_KEY / OPENAI_BASE_URL not configured")
        if host not in s.allowed_domains:
            raise HTTPException(403, f"provider not in allow-list: {host}")
        target = f"{s.openai_base_url}/{path}"
        if request.url.query:
            target += f"?{request.url.query}"
        headers = {
            k: v for k, v in request.headers.items()
            if k.lower() not in ("host", "content-length", "accept-encoding", "authorization")
        }
        headers["Authorization"] = f"Bearer {s.openai_api_key}"
        headers["User-Agent"] = s.user_agent
        body = await request.body()
        resp = await client.request(
            request.method, target, headers=headers, content=body, timeout=s.openai_timeout
        )
        return Response(content=resp.content, status_code=resp.status_code,
                        media_type=resp.headers.get("content-type"))

    @app.api_route("/openai", methods=["POST", "GET"])
    async def openai_root(request: Request) -> Response:
        return await openai_passthrough("chat/completions", request)

    return app


app = create_app()
