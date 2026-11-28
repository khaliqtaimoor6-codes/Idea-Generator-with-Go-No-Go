"""Runtime settings for M2, read from environment variables (ConfigMap / Secret on k8s)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    verdict_ttl_s: int
    retrieval_ttl_s: int


def get_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("APP_DATABASE_URL", "sqlite:///./profile-dev.db"),
        redis_url=os.environ.get("REDIS_URL", ""),
        verdict_ttl_s=int(os.environ.get("VERDICT_CACHE_TTL_S", "86400")),
        retrieval_ttl_s=int(os.environ.get("RETRIEVAL_CACHE_TTL_S", "3600")),
    )
