"""Gateway settings from environment variables. JWT_SECRET comes from a k8s Secret."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    jwt_secret: str
    profile_url: str
    orchestrator_url: str
    token_ttl_s: int = 12 * 3600
    rate_per_min: int = 120  # any authenticated call
    runs_per_min: int = 10  # calls that start paid work
    auth_per_min: int = 10  # login/register per IP
    timeout_s: float = 30.0


def get_settings() -> Settings:
    secret = os.environ.get("JWT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET must be set (at least 32 characters)")
    return Settings(
        jwt_secret=secret,
        profile_url=os.environ["PROFILE_URL"],
        orchestrator_url=os.environ["ORCHESTRATOR_URL"],
        rate_per_min=int(os.environ.get("RATE_PER_MIN", "120")),
        runs_per_min=int(os.environ.get("RUNS_PER_MIN", "10")),
        auth_per_min=int(os.environ.get("AUTH_PER_MIN", "10")),
    )
# demo release
