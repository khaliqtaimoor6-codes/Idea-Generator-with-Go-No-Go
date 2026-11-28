"""Redis cache for verdicts and retrieval. Keys carry every version that can change the answer."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Protocol

from src.schemas import CacheKeyIn


class KV(Protocol):
    def get(self, key: str) -> Any: ...
    def set(self, key: str, value: str, ex: int | None = None) -> Any: ...


class MemoryKV:
    """Fallback when REDIS_URL is unset (local dev only). No TTL enforcement."""

    def __init__(self) -> None:
        self._d: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self._d.get(key)

    def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self._d[key] = value
        return True


def verdict_key(k: CacheKeyIn) -> str:
    return (f"verdict:{k.idea_id}:v{k.version}:p{k.profile_version}"
            f":r{k.rubric_version}:w{k.weights_version}")


def retrieval_key(query: str, filters: dict[str, Any], kb_version: str) -> str:
    raw = json.dumps({"q": query, "f": filters}, sort_keys=True)
    return f"retrieval:{kb_version}:{hashlib.sha256(raw.encode()).hexdigest()[:32]}"


class Cache:
    def __init__(self, kv: KV, verdict_ttl_s: int, retrieval_ttl_s: int) -> None:
        self.kv = kv
        self.ttl = {"verdict": verdict_ttl_s, "retrieval": retrieval_ttl_s}
        self.stats = {"hit": 0, "miss": 0}

    def get(self, key: str) -> Any | None:
        raw = self.kv.get(key)
        if raw is None:
            self.stats["miss"] += 1
            return None
        self.stats["hit"] += 1
        return json.loads(raw)

    def put(self, key: str, value: Any) -> None:
        self.kv.set(key, json.dumps(value), ex=self.ttl[key.split(":", 1)[0]])


def make_kv(redis_url: str) -> KV:
    if not redis_url:
        return MemoryKV()
    import redis

    return redis.Redis.from_url(redis_url, decode_responses=True)  # type: ignore[no-any-return]
