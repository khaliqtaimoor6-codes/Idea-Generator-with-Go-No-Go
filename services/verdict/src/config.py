"""Loads verdict rules (weights, thresholds, floors) from the ConfigMap file."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

# In the repo this is the root; an image has fewer parents, and sets VERDICT_CONFIG_PATH instead.
_PARENTS = Path(__file__).resolve().parents
DEFAULT_PATH = _PARENTS[min(3, len(_PARENTS) - 1)] / "config" / "verdict.json"


@dataclass(frozen=True)
class VerdictConfig:
    version: str
    t_go: float
    t_no: float
    floor: float
    min_confidence: float
    min_coverage: float
    min_sources: int
    min_platforms: int
    duplicate_differentiation_min: float
    weight_delta: float
    score_delta: float
    weights: dict[str, dict[str, float]]


def load_config(path: str | os.PathLike[str] | None = None) -> VerdictConfig:
    p = Path(path or os.environ.get("VERDICT_CONFIG_PATH") or DEFAULT_PATH)
    raw = json.loads(p.read_text(encoding="utf-8"))
    t, g, s = raw["thresholds"], raw["gates"], raw["sensitivity"]
    for goal, w in raw["weights"].items():
        if abs(sum(w.values()) - 100) > 1e-9:
            raise ValueError(f"weights for {goal} must add to 100")
    return VerdictConfig(
        version=raw["version"], t_go=t["T_go"], t_no=t["T_no"], floor=t["floor"],
        min_confidence=t["min_confidence"], min_coverage=t["min_coverage"], min_sources=g["min_sources"],
        min_platforms=g["min_platforms"],
        duplicate_differentiation_min=g["duplicate_differentiation_min"],
        weight_delta=s["weight_delta"], score_delta=s["score_delta"], weights=raw["weights"],
    )
