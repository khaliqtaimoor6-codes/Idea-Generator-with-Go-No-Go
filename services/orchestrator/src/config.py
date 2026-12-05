"""M3 settings from environment variables (ConfigMap on k8s). No localhost defaults in images."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _f(name: str, default: str) -> float:
    return float(os.environ.get(name, default))


@dataclass(frozen=True)
class Limits:
    max_cost_usd: float = 0.05
    max_steps: int = 200
    max_tokens: int = 60_000
    max_pages: int = 30


@dataclass(frozen=True)
class Settings:
    kb_url: str = ""
    scorers_url: str = ""
    verdict_url: str = ""
    critic_url: str = ""
    profile_url: str = ""
    niche_url: str = ""
    ideation_url: str = ""
    agentops_url: str = ""
    timeout_s: float = 20.0
    retries: int = 2
    deep_search_cost_usd: float = 0.02
    deep_search_pages: int = 20
    deep_search_always: bool = False  # True: every Validate also scouts the web for this idea (M6->M4->M5)
    min_sources: int = 3
    clarify_min_words: int = 12
    max_debate_rounds: int = 3
    limits: Limits = field(default_factory=Limits)


def get_settings() -> Settings:
    e = os.environ.get
    return Settings(
        kb_url=e("KB_URL", ""), scorers_url=e("SCORERS_URL", ""), verdict_url=e("VERDICT_URL", ""),
        critic_url=e("CRITIC_URL", ""), profile_url=e("PROFILE_URL", ""), niche_url=e("NICHE_URL", ""),
        ideation_url=e("IDEATION_URL", ""), agentops_url=e("AGENTOPS_URL", ""),
        timeout_s=_f("CALL_TIMEOUT_S", "20"), retries=int(e("CALL_RETRIES", "2")),
        deep_search_cost_usd=_f("DEEP_SEARCH_COST_USD", "0.02"),
        deep_search_always=e("DEEP_SEARCH", "thin").lower() == "always",
        limits=Limits(max_cost_usd=_f("BUDGET_MAX_COST_USD", "0.05"),
                      max_steps=int(e("BUDGET_MAX_STEPS", "200")),
                      max_tokens=int(e("BUDGET_MAX_TOKENS", "60000")),
                      max_pages=int(e("BUDGET_MAX_PAGES", "30"))),
    )
