"""M1 API Gateway: the only public entrance. Auth, rate limits, input validation, ownership
checks, then forwards to M2 (profile) and M3 (orchestrator). The browser never calls a model,
a scout or any internal module directly."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from src.config import Settings, get_settings
from src.security import AuthError, RateLimited, RateLimiter, issue_token, read_token

Dim = Literal["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Credentials(Strict):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class ProfileBody(Strict):
    skills: list[Annotated[str, Field(max_length=40)]] = Field(default=[], max_length=30)
    interests: list[Annotated[str, Field(max_length=40)]] = Field(default=[], max_length=30)
    hours_per_week: float = Field(ge=0, le=100)
    weeks_available: float = Field(ge=0, le=104)
    team_size: int = Field(ge=1, le=10)
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Literal["startup", "portfolio", "course_project"]


class ValidateBody(Strict):
    title: str = Field(min_length=3, max_length=200)
    idea_text: str = Field(min_length=10, max_length=5_000)


class DiscoverBody(Strict):
    wish: str = Field(default="", max_length=500)
    top_n: int = Field(default=5, ge=1, le=10)


class AnswerBody(Strict):
    text: str = Field(min_length=1, max_length=2_000)


class ApproveBody(Strict):
    approved: bool


class ChallengeBody(Strict):
    run_id: str = Field(max_length=64)
    dimension: Dim
    claim: str = Field(min_length=1, max_length=2_000)
    evidence_ids: list[Annotated[str, Field(max_length=80)]] = Field(default=[], max_length=50)


class WhatIfBody(Strict):
    run_id: str = Field(max_length=64)
    change: str = Field(min_length=3, max_length=1_000)
    idea_text: str | None = Field(default=None, min_length=10, max_length=5_000)


class Upstream:
    def __init__(self, base: str, client: httpx.AsyncClient, name: str) -> None:
        self.base, self.c, self.name = base.rstrip("/"), client, name

    async def call(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = await self.c.request(method, self.base + path, **kw)
        except httpx.HTTPError as e:
            raise HTTPException(502, f"{self.name} unavailable") from e
        if r.status_code >= 500:
            raise HTTPException(502, f"{self.name} error")
        if r.status_code >= 400:  # pass client errors through (404, 409, 401, 422)
            detail = r.json().get("detail", "request rejected") if r.content else "request rejected"
            raise HTTPException(r.status_code, detail)
        return r.json() if r.content else None


def create_app(settings: Settings | None = None,
               transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    s = settings or get_settings()
    client = httpx.AsyncClient(timeout=s.timeout_s, transport=transport)
    m2 = Upstream(s.profile_url, client, "profile service")
    m3 = Upstream(s.orchestrator_url, client, "orchestrator")
    general, runs_rl, auth_rl = (RateLimiter(s.rate_per_min), RateLimiter(s.runs_per_min),
                                 RateLimiter(s.auth_per_min))
    counters = {"requests": 0, "unauthorized": 0}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(title="gateway", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.exception_handler(RateLimited)
    async def on_limit(_: Request, e: RateLimited) -> JSONResponse:
        return JSONResponse({"detail": "too many requests"}, 429, headers={"Retry-After": str(e.retry_after)})

    @app.middleware("http")
    async def count(request: Request, call_next: Any) -> Any:
        counters["requests"] += 1
        return await call_next(request)

    def user(authorization: Annotated[str | None, Header()] = None,
             token: Annotated[str | None, Query(max_length=2048)] = None) -> str:
        """Bearer header; `?token=` only because EventSource cannot set headers."""
        raw = (authorization or "").removeprefix("Bearer ").strip() or (token or "")
        try:
            uid = read_token(raw, s.jwt_secret)
        except AuthError as e:
            counters["unauthorized"] += 1
            raise HTTPException(401, str(e)) from e
        general.check(uid)
        return uid

    User = Annotated[str, Depends(user)]

    def starts_run(uid: User) -> str:
        runs_rl.check(uid)
        return uid

    RunUser = Annotated[str, Depends(starts_run)]

    async def own_run(run_id: str, uid: str) -> None:
        if (await m2.call("GET", f"/runs/{run_id}"))["user_id"] != uid:
            raise HTTPException(404, "run not found")  # never reveal other users' runs

    async def own_idea(idea_id: str, uid: str) -> dict[str, Any]:
        idea: dict[str, Any] = await m2.call("GET", f"/ideas/{idea_id}")
        if idea["user_id"] != uid:
            raise HTTPException(404, "idea not found")
        return idea

    async def profile_of(uid: str) -> tuple[dict[str, Any], int]:
        try:
            p = await m2.call("GET", f"/profiles/{uid}")
        except HTTPException as e:
            if e.status_code == 404:
                raise HTTPException(409, "save your profile first") from e
            raise
        contract = await m2.call("GET", f"/profiles/{uid}/contract")
        return contract, int(p["version"])

    async def register_run(run_id: str, uid: str, kind: str, idea_id: str | None = None) -> None:
        try:
            await m2.call("POST", "/runs", json={"run_id": run_id, "user_id": uid, "kind": kind,
                                                 "idea_id": idea_id})
        except HTTPException as e:
            if e.status_code != 409:  # M3 may have registered the run first; own_run still checks the owner
                raise

    api = APIRouter(prefix="/api")

    # --- auth and profile -----------------------------------------------------------
    def token_for(uid: str) -> dict[str, Any]:
        return {"access_token": issue_token(uid, s.jwt_secret, s.token_ttl_s), "token_type": "bearer",
                "user_id": uid, "expires_in": s.token_ttl_s}

    @api.post("/auth/register", status_code=201)
    async def register(body: Credentials, request: Request) -> dict[str, Any]:
        auth_rl.check(request.client.host if request.client else "unknown")
        u = await m2.call("POST", "/users", json=body.model_dump())
        return token_for(u["id"])

    @api.post("/auth/login")
    async def login(body: Credentials, request: Request) -> dict[str, Any]:
        auth_rl.check(request.client.host if request.client else "unknown")
        u = await m2.call("POST", "/users/login", json=body.model_dump())
        return token_for(u["id"])

    @api.get("/profile")
    async def get_profile(uid: User) -> Any:
        return await m2.call("GET", f"/profiles/{uid}")

    @api.put("/profile")
    async def put_profile(body: ProfileBody, uid: User) -> Any:
        return await m2.call("PUT", f"/profiles/{uid}", json=body.model_dump())

    # --- runs ---------------------------------------------------------------------
    @api.post("/validate", status_code=202)
    async def validate(body: ValidateBody, uid: RunUser) -> dict[str, str]:
        profile, pv = await profile_of(uid)
        idea = await m2.call("POST", "/ideas", json={"user_id": uid, "title": body.title,
                                                    "text": body.idea_text, "source": "own"})
        out = await m3.call("POST", "/validate", json={
            "user_id": uid, "idea_id": idea["id"], "version": 1, "idea_text": body.idea_text,
            "profile": profile, "profile_version": pv})
        await register_run(out["run_id"], uid, "validate", idea["id"])
        return {"run_id": out["run_id"], "idea_id": idea["id"]}

    @api.post("/discover", status_code=202)
    async def discover(body: DiscoverBody, uid: RunUser) -> dict[str, str]:
        profile, pv = await profile_of(uid)
        out = await m3.call("POST", "/discover", json={"user_id": uid, "profile": profile,
                                                      "profile_version": pv, **body.model_dump()})
        await register_run(out["run_id"], uid, "discover")
        return {"run_id": out["run_id"]}

    @api.get("/runs/{run_id}")
    async def run_status(run_id: str, uid: User) -> Any:
        await own_run(run_id, uid)
        return await m3.call("GET", f"/runs/{run_id}")

    @api.get("/runs/{run_id}/events")
    async def run_events(run_id: str, uid: User) -> StreamingResponse:
        await own_run(run_id, uid)

        async def relay() -> AsyncIterator[bytes]:
            async with client.stream("GET", f"{m3.base}/runs/{run_id}/events",
                                     timeout=httpx.Timeout(None, connect=10)) as r:
                async for chunk in r.aiter_bytes():
                    yield chunk

        return StreamingResponse(relay(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @api.post("/runs/{run_id}/answer")
    async def answer(run_id: str, body: AnswerBody, uid: User) -> Any:
        await own_run(run_id, uid)
        return await m3.call("POST", f"/runs/{run_id}/answer", json=body.model_dump())

    @api.post("/runs/{run_id}/approve")
    async def approve(run_id: str, body: ApproveBody, uid: User) -> Any:
        await own_run(run_id, uid)
        return await m3.call("POST", f"/runs/{run_id}/approve", json=body.model_dump())

    # --- ideas -----------------------------------------------------------------------
    @api.get("/ideas")
    async def ideas(uid: User) -> Any:
        return await m2.call("GET", "/ideas", params={"user_id": uid})

    @api.get("/ideas/{idea_id}/versions")
    async def versions(idea_id: str, uid: User) -> Any:
        await own_idea(idea_id, uid)
        return await m2.call("GET", f"/ideas/{idea_id}/versions")

    @api.get("/ideas/{idea_id}/verdict")
    async def idea_verdict(idea_id: str, uid: User, version: int | None = None) -> Any:
        await own_idea(idea_id, uid)
        return await m2.call("GET", f"/ideas/{idea_id}/verdict",
                             params={"version": version} if version else None)

    @api.get("/compare")
    async def compare(a: str, b: str, uid: User) -> Any:
        await own_idea(a, uid)
        await own_idea(b, uid)
        return await m2.call("GET", "/ideas/compare", params={"a": a, "b": b})

    @api.post("/ideas/{idea_id}/challenge")
    async def challenge(idea_id: str, body: ChallengeBody, uid: User) -> Any:
        await own_idea(idea_id, uid)
        await own_run(body.run_id, uid)
        return await m3.call("POST", f"/runs/{body.run_id}/challenge",
                             json=body.model_dump(exclude={"run_id"}))

    @api.post("/ideas/{idea_id}/whatif", status_code=202)
    async def whatif(idea_id: str, body: WhatIfBody, uid: RunUser) -> dict[str, Any]:
        await own_idea(idea_id, uid)
        await own_run(body.run_id, uid)
        current = (await m2.call("GET", f"/ideas/{idea_id}/versions"))[-1]
        text = body.idea_text or f"{current['text']}\nChange: {body.change}"
        v = await m2.call("POST", f"/ideas/{idea_id}/versions", json={"text": text, "change": body.change})
        out = await m3.call("POST", f"/runs/{body.run_id}/whatif",
                            json={"idea_text": text, "new_version": v["version"]})
        await register_run(out["run_id"], uid, "validate", idea_id)
        return {"run_id": out["run_id"], "version": v["version"]}

    app.include_router(api)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    async def ready() -> JSONResponse:
        try:
            await m2.call("GET", "/health")
            await m3.call("GET", "/health")
        except HTTPException:
            return JSONResponse({"status": "not_ready"}, 503)
        return JSONResponse({"status": "ready"})

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics() -> str:
        rejected = general.rejected + runs_rl.rejected + auth_rl.rejected
        return ("# TYPE m1_requests_total counter\n"
                f"m1_requests_total {counters['requests']}\n"
                "# TYPE m1_unauthorized_total counter\n"
                f"m1_unauthorized_total {counters['unauthorized']}\n"
                "# TYPE m1_rate_limited_total counter\n"
                f"m1_rate_limited_total {rejected}\n")

    return app
