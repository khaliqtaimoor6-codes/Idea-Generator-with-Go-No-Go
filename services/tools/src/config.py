"""Service configuration from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    stub_mode: bool
    service_name: str
    version: str
    anthropic_api_key: str | None
    allowed_domains: list[str]
    rate_limit_per_domain: float  # requests per second per domain
    request_timeout: float
    anthropic_timeout: float  # hosted-LLM calls need at least 120 s
    max_retries: int  # retries for 5xx / network errors only, never for 4xx
    backoff_base: float
    user_agent: str
    # OpenAI-compatible hosted model (Groq, Gemini, OpenRouter...). Optional: /openai answers 503 without it.
    openai_api_key: str | None = None
    openai_base_url: str = ""
    openai_timeout: float = 120.0


def load_settings() -> Settings:
    return Settings(
        stub_mode=os.environ.get("STUB_MODE", "true").lower() == "true",
        service_name=os.environ.get("SERVICE_NAME", "tools"),
        version=os.environ.get("SERVICE_VERSION", "0.1.0"),
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY"),
        allowed_domains=[
            d.strip().lower()
            for d in os.environ.get(
                "ALLOWED_DOMAINS",
                "hacker-news.firebaseio.com,api.github.com,raw.githubusercontent.com,"
                "api.anthropic.com,api.stackexchange.com",
            ).split(",")
            if d.strip()
        ],
        rate_limit_per_domain=float(os.environ.get("RATE_LIMIT_PER_DOMAIN", "1.0")),
        request_timeout=float(os.environ.get("REQUEST_TIMEOUT", "15.0")),
        anthropic_timeout=max(120.0, float(os.environ.get("ANTHROPIC_TIMEOUT", "120.0"))),
        max_retries=int(os.environ.get("MAX_RETRIES", "3")),
        backoff_base=float(os.environ.get("BACKOFF_BASE", "1.0")),
        user_agent=os.environ.get(
            "USER_AGENT", "IdeaValidatorToolLayer/0.2 (+course project; contact: course staff)"
        ),
        openai_api_key=os.environ.get("OPENAI_API_KEY"),
        openai_base_url=os.environ.get("OPENAI_BASE_URL", "").rstrip("/"),
        openai_timeout=max(120.0, float(os.environ.get("OPENAI_TIMEOUT", "120.0"))),
    )
