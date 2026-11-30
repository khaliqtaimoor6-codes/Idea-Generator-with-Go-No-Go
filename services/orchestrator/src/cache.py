"""Verdict and retrieval caching through M2's Redis. Strictly best-effort: if a version cannot be read
or M2 is down, the run simply goes uncached, so a stale answer can never survive a rule change."""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

import httpx

from contracts import EvidenceItem, Profile

log = logging.getLogger("orchestrator")


class HttpCache:
    def __init__(self, s: Any, client: httpx.AsyncClient) -> None:
        self.s, self.c = s, client

    async def _get(self, url: str) -> Any:
        r = await self.c.get(url, timeout=3)
        r.raise_for_status()
        return r.json()

    async def _post(self, path: str, body: Any, method: str = "POST") -> Any:
        r = await self.c.request(method, self.s.profile_url.rstrip("/") + path, json=body, timeout=3)
        r.raise_for_status()
        return r.json() if r.content else None

    async def _kb_version(self) -> str:
        return str((await self._get(self.s.kb_url.rstrip("/") + "/stats"))["last_ingestion"])

    async def get_retrieval(self, query: str) -> list[EvidenceItem] | None:
        try:
            body = {"query": query, "kb_version": await self._kb_version()}
            out = await self._post("/cache/retrieval/lookup", body)
            return [EvidenceItem.model_validate(x) for x in out["value"]] if out["hit"] else None
        except Exception as e:  # noqa: BLE001 - caching must never break a run
            log.warning("retrieval cache unavailable: %s", e)
            return None

    async def put_retrieval(self, query: str, items: list[EvidenceItem]) -> None:
        try:
            await self._post("/cache/retrieval", {"query": query, "kb_version": await self._kb_version(),
                             "value": [i.model_dump(mode="json") for i in items]}, "PUT")
        except Exception as e:  # noqa: BLE001
            log.warning("retrieval cache unavailable: %s", e)

    async def verdict_key(self, text: str, profile: Profile, profile_version: int) -> dict[str, Any] | None:
        """Everything that can change a verdict: idea, profile, rubrics, prompts, weights and KB data."""
        try:
            registry = await self._get(self.s.agentops_url.rstrip("/") + "/registry")
            weights = (await self._get(self.s.verdict_url.rstrip("/") + "/ready"))["config"]
            rules = json.dumps([registry, await self._kb_version()], sort_keys=True)
            idea = json.dumps([text, profile.model_dump(mode="json")], sort_keys=True)
            return {"idea_id": hashlib.sha256(idea.encode()).hexdigest()[:32], "version": 1,
                    "profile_version": profile_version, "weights_version": weights,
                    "rubric_version": hashlib.sha256(rules.encode()).hexdigest()[:16]}
        except Exception as e:  # noqa: BLE001
            log.warning("verdict cache unavailable: %s", e)
            return None

    async def get_verdict(self, key: dict[str, Any]) -> dict[str, Any] | None:
        try:
            out = await self._post("/cache/verdict/lookup", key)
            return out["value"] if out["hit"] else None
        except Exception as e:  # noqa: BLE001
            log.warning("verdict cache unavailable: %s", e)
            return None

    async def put_verdict(self, key: dict[str, Any], verdict: dict[str, Any],
                          context: dict[str, Any]) -> None:
        try:
            await self._post("/cache/verdict", {"key": key, "verdict": verdict, "context": context}, "PUT")
        except Exception as e:  # noqa: BLE001
            log.warning("verdict cache unavailable: %s", e)
