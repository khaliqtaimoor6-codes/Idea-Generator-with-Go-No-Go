"""Interfaces to other modules. Workflows depend on these Protocols, never on HTTP directly."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

import httpx
from pydantic import BaseModel

from contracts import (
    CheckRequest,
    CheckResponse,
    Profile,
    RailResponse,
    ScoreIdeaRequest,
    ScoreIdeaResponse,
    SearchRequest,
    SearchResponse,
    TraceRecord,
    Verdict,
    VerdictRequest,
)
from src.cache import HttpCache

M = TypeVar("M", bound=BaseModel)


class KnowledgeBase(Protocol):  # M6
    async def search(self, req: SearchRequest) -> SearchResponse: ...


class Scorers(Protocol):  # M9
    async def score(self, req: ScoreIdeaRequest) -> ScoreIdeaResponse: ...


class VerdictEngine(Protocol):  # M11
    async def verdict(self, req: VerdictRequest) -> Verdict: ...
    async def challenge(self, req: VerdictRequest, accepted: list[str]) -> Verdict: ...


class Critic(Protocol):  # M12
    async def rail(self, text: str) -> RailResponse: ...
    async def check(self, req: CheckRequest) -> CheckResponse: ...


class Niches(Protocol):  # M7
    async def niches(self, profile: Profile, wish: str) -> list[dict[str, Any]]: ...


class Ideation(Protocol):  # M8
    async def propose(self, profile: Profile, niches: list[dict[str, Any]],
                      run_id: str = "") -> list[dict[str, Any]]: ...
    async def skeptic(self, ideas: list[dict[str, Any]], run_id: str = "") -> list[dict[str, Any]]: ...


class Store(Protocol):  # M2
    async def create_idea(self, user_id: str, title: str, text: str, source: str) -> str: ...
    async def save_verdict(self, verdict: Verdict, profile_version: int) -> None: ...
    async def update_run(self, run_id: str, **fields: Any) -> None: ...


@dataclass
class Deps:
    kb: KnowledgeBase
    scorers: Scorers
    verdict: VerdictEngine
    critic: Critic
    niches: Niches
    ideation: Ideation
    store: Store
    cache: HttpCache | None = None


class Costed(list[dict[str, Any]]):
    """A list result that also says what the model call cost (M8 sends it in headers)."""

    def __init__(self, items: list[dict[str, Any]], cost_usd: float, tokens_in: int, tokens_out: int) -> None:
        super().__init__(items)
        self.cost_usd, self.tokens_in, self.tokens_out = cost_usd, tokens_in, tokens_out


# --- HTTP implementations -------------------------------------------------------
class _Http:
    def __init__(self, base_url: str, client: httpx.AsyncClient) -> None:
        self.base, self.c = base_url.rstrip("/"), client

    async def post(self, path: str, body: Any, model: type[M]) -> M:
        r = await self.c.post(self.base + path, json=body)
        r.raise_for_status()
        return model.model_validate(r.json())  # invalid JSON from a module raises here

    async def post_json(self, path: str, body: Any) -> Any:
        r = await self.c.post(self.base + path, json=body)
        r.raise_for_status()
        return r.json()


def _dump(m: BaseModel) -> Any:
    return m.model_dump(mode="json")


class HttpKB(_Http):
    async def search(self, req: SearchRequest) -> SearchResponse:
        return await self.post("/search", _dump(req), SearchResponse)


class HttpScorers(_Http):
    async def score(self, req: ScoreIdeaRequest) -> ScoreIdeaResponse:
        return await self.post("/score-idea", _dump(req), ScoreIdeaResponse)


class HttpVerdict(_Http):
    async def verdict(self, req: VerdictRequest) -> Verdict:
        return await self.post("/verdict", _dump(req), Verdict)

    async def challenge(self, req: VerdictRequest, accepted: list[str]) -> Verdict:
        return await self.post("/challenge", {"request": _dump(req), "accepted_objections": accepted},
                               Verdict)


class HttpCritic(_Http):
    async def rail(self, text: str) -> RailResponse:
        return await self.post("/rail", {"text": text}, RailResponse)

    async def check(self, req: CheckRequest) -> CheckResponse:
        return await self.post("/check", _dump(req), CheckResponse)


class HttpNiches(_Http):
    async def niches(self, profile: Profile, wish: str) -> list[dict[str, Any]]:
        r = await self.c.get(self.base + "/niches", params={"wish": wish, "goal": profile.goal})
        r.raise_for_status()
        return list(r.json())


class HttpIdeation(_Http):
    async def _costed(self, path: str, body: Any) -> Costed:
        r = await self.c.post(self.base + path, json=body)
        r.raise_for_status()
        return Costed(r.json(), float(r.headers.get("X-Cost-Usd", 0)),
                      int(r.headers.get("X-Tokens-In", 0)), int(r.headers.get("X-Tokens-Out", 0)))

    async def propose(self, profile: Profile, niches: list[dict[str, Any]],
                      run_id: str = "") -> list[dict[str, Any]]:
        return await self._costed("/propose", {"profile": _dump(profile), "niches": niches,
                                               "run_id": run_id or None})

    async def skeptic(self, ideas: list[dict[str, Any]], run_id: str = "") -> list[dict[str, Any]]:
        return await self._costed("/skeptic", {"ideas": ideas, "run_id": run_id or None})


class HttpStore(_Http):
    async def record_approval(self, run_id: str, action: str, cost: float, approved: bool) -> None:
        a = await self.post_json(f"/runs/{run_id}/approvals", {"action": action, "estimated_cost": cost})
        await self.post_json(f"/runs/{run_id}/approvals/{a['id']}",
                             {"decision": "approved" if approved else "declined"})

    async def create_run(self, run_id: str, user_id: str, kind: str) -> None:
        await self.post_json("/runs", {"run_id": run_id, "user_id": user_id, "kind": kind})

    async def create_idea(self, user_id: str, title: str, text: str, source: str) -> str:
        out = await self.post_json("/ideas", {"user_id": user_id, "title": title, "text": text,
                                              "source": source})
        return str(out["id"])

    async def save_verdict(self, verdict: Verdict, profile_version: int) -> None:
        await self.post_json("/verdicts", {"verdict": _dump(verdict), "profile_version": profile_version})

    async def update_run(self, run_id: str, **fields: Any) -> None:
        r = await self.c.patch(f"{self.base}/runs/{run_id}", json=fields)
        r.raise_for_status()


class HttpTraceSink(_Http):  # M13
    async def write(self, rec: TraceRecord) -> None:
        await self.post_json("/trace", _dump(rec))


def http_deps(s: Any, client: httpx.AsyncClient) -> Deps:
    return Deps(kb=HttpKB(s.kb_url, client), scorers=HttpScorers(s.scorers_url, client),
                verdict=HttpVerdict(s.verdict_url, client), critic=HttpCritic(s.critic_url, client),
                niches=HttpNiches(s.niche_url, client), ideation=HttpIdeation(s.ideation_url, client),
                store=HttpStore(s.profile_url, client),
                cache=HttpCache(s, client) if s.profile_url else None)
