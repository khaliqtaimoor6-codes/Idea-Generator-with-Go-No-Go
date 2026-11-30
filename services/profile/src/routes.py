"""HTTP layer: validation and status codes only. Logic lives in services.py."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from contracts import Profile, Verdict
from src.cache import Cache, retrieval_key, verdict_key
from src.models import Idea, IdeaVersion, ProfileRow
from src.repositories import IdeaRepo, ProfileRepo, RunRepo, UserRepo
from src.schemas import (
    ApprovalDecision,
    ApprovalIn,
    ApprovalOut,
    CacheKeyIn,
    IdeaIn,
    IdeaOut,
    LoginIn,
    ProfileIn,
    ProfileOut,
    RegisterIn,
    RunIn,
    RunOut,
    RunUpdate,
    TurnIn,
    UserOut,
    VersionIn,
    VersionOut,
)
from src.services import AccountService, IdeaService, NotFound, RunService

router = APIRouter()


def get_session(request: Request) -> Iterator[Session]:
    yield from request.app.state.db.session()


def get_cache(request: Request) -> Cache:
    return request.app.state.cache  # type: ignore[no-any-return]


SessionDep = Annotated[Session, Depends(get_session)]
CacheDep = Annotated[Cache, Depends(get_cache)]


def accounts(s: SessionDep) -> AccountService:
    return AccountService(UserRepo(s), ProfileRepo(s))


def ideas(s: SessionDep) -> IdeaService:
    return IdeaService(IdeaRepo(s), UserRepo(s))


def runs(s: SessionDep) -> RunService:
    return RunService(RunRepo(s))


Accounts = Annotated[AccountService, Depends(accounts)]
Ideas = Annotated[IdeaService, Depends(ideas)]
Runs = Annotated[RunService, Depends(runs)]


def _profile_out(row: ProfileRow) -> ProfileOut:
    return ProfileOut(user_id=row.user_id, version=row.version, skills=row.skills,
                      interests=row.interests, hours_per_week=row.hours_per_week,
                      weeks_available=row.weeks_available, team_size=row.team_size,
                      compute=row.compute, goal=row.goal)  # type: ignore[arg-type]


def _version_out(v: IdeaVersion) -> VersionOut:
    return VersionOut(idea_id=v.idea_id, version=v.version, text=v.text, change=v.change,
                      created_at=v.created_at)


def _idea_out(svc: IdeaService, idea: Idea) -> IdeaOut:
    try:
        latest = svc.latest_verdict(idea.id)["verdict"]
    except NotFound:
        latest = None
    return IdeaOut(id=idea.id, user_id=idea.user_id, title=idea.title, source=idea.source,
                   created_at=idea.created_at,
                   latest_version=svc.ideas.latest_version_number(idea.id), latest_verdict=latest)


# --- users and profiles -------------------------------------------------------
@router.post("/users", response_model=UserOut, status_code=201)
def register(body: RegisterIn, svc: Accounts) -> UserOut:
    u = svc.register(body.email, body.password)
    return UserOut(id=u.id, email=u.email)


@router.post("/users/login", response_model=UserOut)
def login(body: LoginIn, svc: Accounts) -> UserOut:
    u = svc.login(body.email, body.password)
    return UserOut(id=u.id, email=u.email)


@router.get("/profiles/{user_id}", response_model=ProfileOut)
def get_profile(user_id: str, svc: Accounts) -> ProfileOut:
    return _profile_out(svc.get_profile(user_id))


@router.get("/profiles/{user_id}/contract", response_model=Profile)
def get_profile_contract(user_id: str, svc: Accounts) -> Profile:
    """Profile in the shared contract shape, for M3/M9/M11."""
    return svc.as_contract(svc.get_profile(user_id))


@router.put("/profiles/{user_id}", response_model=ProfileOut)
def put_profile(user_id: str, body: ProfileIn, svc: Accounts) -> ProfileOut:
    return _profile_out(svc.put_profile(user_id, body))


# --- ideas, versions, verdicts -------------------------------------------------
@router.post("/ideas", response_model=IdeaOut, status_code=201)
def create_idea(body: IdeaIn, svc: Ideas) -> IdeaOut:
    return _idea_out(svc, svc.create(body))


@router.get("/ideas", response_model=list[IdeaOut])
def list_ideas(user_id: str, svc: Ideas) -> list[IdeaOut]:
    return [_idea_out(svc, i) for i in svc.ideas.list_for_user(user_id)]


@router.get("/ideas/compare")
def compare(a: str, b: str, svc: Ideas) -> dict[str, Any]:
    return svc.compare(a, b)


@router.get("/ideas/{idea_id}", response_model=IdeaOut)
def get_idea(idea_id: str, svc: Ideas) -> IdeaOut:
    return _idea_out(svc, svc.get(idea_id))


@router.get("/ideas/{idea_id}/versions", response_model=list[VersionOut])
def list_versions(idea_id: str, svc: Ideas) -> list[VersionOut]:
    svc.get(idea_id)
    return [_version_out(v) for v in svc.ideas.versions(idea_id)]


@router.post("/ideas/{idea_id}/versions", response_model=VersionOut, status_code=201)
def add_version(idea_id: str, body: VersionIn, svc: Ideas) -> VersionOut:
    return _version_out(svc.new_version(idea_id, body))


class VerdictIn(BaseModel):
    verdict: Verdict
    profile_version: int


@router.post("/verdicts", status_code=201)
def record_verdict(body: VerdictIn, svc: Ideas) -> dict[str, int]:
    return {"id": svc.record_verdict(body.verdict, body.profile_version).id}


@router.get("/ideas/{idea_id}/verdict")
def latest_verdict(idea_id: str, svc: Ideas, version: int | None = None) -> dict[str, Any]:
    return svc.latest_verdict(idea_id, version)


@router.get("/ideas/{idea_id}/conversation")
def get_conversation(idea_id: str, svc: Ideas) -> list[Any]:
    svc.get(idea_id)
    return svc.ideas.conversation(idea_id).turns


@router.post("/ideas/{idea_id}/conversation", status_code=201)
def add_turn(idea_id: str, body: TurnIn, svc: Ideas) -> list[Any]:
    svc.get(idea_id)
    return svc.ideas.append_turn(idea_id, body.model_dump()).turns


# --- runs and approvals ------------------------------------------------------
@router.post("/runs", response_model=RunOut, status_code=201)
def create_run(body: RunIn, svc: Runs) -> Any:
    return svc.create(body)


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: str, svc: Runs) -> Any:
    return svc.get(run_id)


@router.patch("/runs/{run_id}", response_model=RunOut)
def update_run(run_id: str, body: RunUpdate, svc: Runs) -> Any:
    return svc.update(run_id, body)


@router.post("/runs/{run_id}/approvals", response_model=ApprovalOut, status_code=201)
def request_approval(run_id: str, body: ApprovalIn, svc: Runs) -> Any:
    return svc.request_approval(run_id, body)


@router.get("/runs/{run_id}/approvals", response_model=list[ApprovalOut])
def list_approvals(run_id: str, svc: Runs) -> Any:
    svc.get(run_id)
    return svc.runs.approvals(run_id)


@router.post("/runs/{run_id}/approvals/{approval_id}", response_model=ApprovalOut)
def decide_approval(run_id: str, approval_id: int, body: ApprovalDecision, svc: Runs) -> Any:
    return svc.decide(run_id, approval_id, body.decision)


# --- cache (hits are visible through X-Cache and /metrics) -----------------------
class VerdictCachePut(BaseModel):
    key: CacheKeyIn
    verdict: Verdict
    context: dict[str, Any] = {}  # what M3 needs to challenge a cached verdict


class RetrievalKeyIn(BaseModel):
    query: str
    filters: dict[str, Any] = {}
    kb_version: str


class RetrievalCachePut(RetrievalKeyIn):
    value: list[dict[str, Any]]


def _lookup(cache: Cache, key: str, response: Response) -> dict[str, Any]:
    value = cache.get(key)
    response.headers["X-Cache"] = "HIT" if value is not None else "MISS"
    return {"key": key, "hit": value is not None, "value": value}


@router.post("/cache/verdict/lookup")
def verdict_lookup(body: CacheKeyIn, cache: CacheDep, response: Response) -> dict[str, Any]:
    return _lookup(cache, verdict_key(body), response)


@router.put("/cache/verdict", status_code=204, response_class=Response, response_model=None)
def verdict_put(body: VerdictCachePut, cache: CacheDep) -> None:
    cache.put(verdict_key(body.key), {**body.verdict.model_dump(mode="json"), "_context": body.context})


@router.post("/cache/retrieval/lookup")
def retrieval_lookup(body: RetrievalKeyIn, cache: CacheDep, response: Response) -> dict[str, Any]:
    return _lookup(cache, retrieval_key(body.query, body.filters, body.kb_version), response)


@router.put("/cache/retrieval", status_code=204, response_class=Response, response_model=None)
def retrieval_put(body: RetrievalCachePut, cache: CacheDep) -> None:
    cache.put(retrieval_key(body.query, body.filters, body.kb_version), body.value)
