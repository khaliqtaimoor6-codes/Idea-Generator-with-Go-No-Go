"""M11 Verdict Engine: deterministic rules from Description section 5. No LLM here."""
from __future__ import annotations

import itertools
from typing import Literal

from contracts import (
    DIMENSIONS,
    Dimension,
    DimensionScore,
    Stability,
    Verdict,
    VerdictLabel,
    VerdictRequest,
    WhatIfChange,
)
from src.config import VerdictConfig

ENGINE_VERSION = "m11@v3"
FLOOR_DIMS = DIMENSIONS[:5]  # the floor applies to the first five dimensions
WHATIF_STEP = 0.5
GATE_NEEDS = {"feasibility": Dimension.feasibility, "risk": Dimension.risk,
              "duplicate": Dimension.competition}

Values = dict[Dimension, float]
Weights = dict[str, float]
GateResult = Literal["pass", "fail"]


def _by_dim(scores: list[DimensionScore]) -> dict[Dimension, DimensionScore]:
    got = {s.dimension: s for s in scores}
    missing = [d.value for d in DIMENSIONS if d not in got]
    if missing or len(scores) != len(DIMENSIONS):
        raise ValueError(f"need exactly one score per dimension, missing: {missing}")
    return got


def weighted_score(values: Values, weights: Weights) -> float:
    """Sum of weight x score (0-5), scaled to 0-100."""
    return sum(weights[d.value] * values[d] for d in DIMENSIONS) / 5


def confidence(scores: list[DimensionScore], n_sources: int) -> float:
    mean = sum(s.confidence for s in scores) / len(scores)
    return 0.7 * mean + 0.3 * min(1.0, n_sources / 5)


def classify(values: Values, weights: Weights, cfg: VerdictConfig) -> tuple[VerdictLabel, float]:
    score = weighted_score(values, weights)
    floor_ok = all(values[d] >= cfg.floor for d in FLOOR_DIMS)
    if score >= cfg.t_go and floor_ok:
        return "GO", score
    if score >= cfg.t_no:
        return "PIVOT", score
    return "NO-GO", score


def shift_weight(weights: Weights, dim: str, factor: float) -> Weights:
    """Move one weight by `factor`; share the difference over the others in proportion."""
    new_w = weights[dim] * (1 + factor)
    rest = {k: v for k, v in weights.items() if k != dim}
    rest_total = sum(rest.values())
    scale = (100 - new_w) / rest_total if rest_total else 0.0
    out = {k: v * scale for k, v in rest.items()}
    out[dim] = new_w
    return out


def _sign(x: int) -> str:
    return "+" if x > 0 else "-"


def sensitivity(values: Values, weights: Weights, scores: dict[Dimension, DimensionScore],
                base: VerdictLabel, cfg: VerdictConfig) -> dict[str, object]:
    runs = 0
    flips: list[dict[str, object]] = []
    for d in DIMENSIONS:
        for sign in (-1, 1):
            label, s = classify(values, shift_weight(weights, d.value, sign * cfg.weight_delta), cfg)
            runs += 1
            if label != base:
                pct = int(cfg.weight_delta * 100)
                flips.append({"change": f"weight {d.value} {_sign(sign)}{pct}%",
                              "score": round(s, 2), "verdict": label})
    least = min((d for d in DIMENSIONS if scores[d].evidence_ids or scores[d].confidence > 0),
                key=lambda d: (scores[d].confidence, DIMENSIONS.index(d)))
    for sign in (-1, 1):
        v = dict(values)
        v[least] = min(5.0, max(0.0, v[least] + sign * cfg.score_delta))
        label, s = classify(v, weights, cfg)
        runs += 1
        if label != base:
            flips.append({"change": f"score {least.value} {_sign(sign)}{cfg.score_delta:g}",
                          "score": round(s, 2), "verdict": label})
    return {"runs": runs, "flipped": len(flips), "flips": flips}


def _is_stable_go(values: Values, weights: Weights, scores: dict[Dimension, DimensionScore],
                  cfg: VerdictConfig) -> bool:
    label, _ = classify(values, weights, cfg)
    return label == "GO" and sensitivity(values, weights, scores, "GO", cfg)["flipped"] == 0


# What to do, never which score to reach: this text becomes part of the idea, so a target score in it
# would tell the scorer its answer.
ADVICE: dict[Dimension, str] = {
    Dimension.demand_pain: "Focus on one recurring complaint that several sources report",
    Dimension.competition: "Narrow to a smaller user group that current products ignore",
    Dimension.differentiation: "Build around one feature that the closest products lack",
    Dimension.feasibility: "Cut the first version to one core feature that fits your hours and skills",
    Dimension.risk: "Remove the part that handles sensitive data or depends on one platform",
    Dimension.learning: "Add a component that teaches a skill you want to show",
}


def what_would_make_go(values: Values, weights: Weights, scores: dict[Dimension, DimensionScore],
                       cfg: VerdictConfig, limit: int = 3) -> list[WhatIfChange]:
    """Smallest change that gives GO: one dimension if possible, otherwise two; stable GO preferred.
    Within the same size, the weakest dimension comes first."""
    options: list[tuple[Dimension, ...]] = [(d,) for d in DIMENSIONS]
    pairs: list[tuple[Dimension, ...]] = list(itertools.combinations(DIMENSIONS, 2))
    for group in (options, pairs):
        for stable in (True, False):
            found: list[tuple[float, float, WhatIfChange]] = []
            for dims in group:
                hit = _smallest_raise(dims, values, weights, scores, cfg, stable)
                if hit:
                    delta, new = hit
                    found.append((delta, sum(values[d] for d in dims), WhatIfChange(
                        change=" and ".join(ADVICE[d] if k == 0 else ADVICE[d][0].lower() + ADVICE[d][1:]
                                            for k, d in enumerate(dims)),
                        dimension=dims[0], new_score_value=new[dims[0]],
                        new_score=round(weighted_score(new, weights), 2), new_verdict="GO")))
            if found:
                found.sort(key=lambda f: (f[0], f[1]))
                return [c for _, _, c in found[:limit]]
    return []


def _smallest_raise(dims: tuple[Dimension, ...], values: Values, weights: Weights,
                    scores: dict[Dimension, DimensionScore], cfg: VerdictConfig,
                    stable: bool) -> tuple[float, Values] | None:
    best: tuple[float, Values] | None = None
    steps = [[k * WHATIF_STEP for k in range(1, int((5 - values[d]) / WHATIF_STEP + 1e-9) + 1)] for d in dims]
    for combo in itertools.product(*steps):
        delta = sum(combo)
        if best and delta >= best[0]:
            continue
        new = {**values, **{d: values[d] + x for d, x in zip(dims, combo, strict=True)}}
        is_go = classify(new, weights, cfg)[0] == "GO"
        if is_go and (not stable or _is_stable_go(new, weights, scores, cfg)):
            best = (delta, new)
    return best


def apply_challenges(scores: list[DimensionScore],
                     accepted: list[Dimension]) -> list[DimensionScore]:
    """Each accepted objection lowers its score by 0.5 (at most 1.0) and confidence by 0.1."""
    out = []
    for s in scores:
        n = min(2, sum(1 for d in accepted if d == s.dimension))
        out.append(s.model_copy(update={
            "score": max(0.0, s.score - 0.5 * n),
            "confidence": max(0.0, round(s.confidence - 0.1 * n, 4)),
        }))
    return out


def _gates(
    req: VerdictRequest, values: Values, cfg: VerdictConfig
) -> tuple[dict[str, GateResult], list[str], VerdictLabel | None]:
    ev, g, hours = req.evidence, req.gates, req.profile.available_hours
    gates = {
        "evidence": ev.n_sources >= cfg.min_sources and ev.n_platforms >= cfg.min_platforms,
        "feasibility": g.estimated_effort_hours <= hours,
        "risk": not g.risk_blocker,
        "duplicate": (not g.duplicate_product
                      or values[Dimension.differentiation] >= cfg.duplicate_differentiation_min),
    }
    result: dict[str, GateResult] = {k: "pass" if ok else "fail" for k, ok in gates.items()}
    if not gates["evidence"]:
        return result, [f"Evidence gate: {ev.n_sources} sources on {ev.n_platforms} platforms; "
                        f"need {cfg.min_sources}+ sources on {cfg.min_platforms}+ platforms."], \
            "INSUFFICIENT_EVIDENCE"
    if not gates["feasibility"]:
        gap = g.estimated_effort_hours - hours
        return result, [f"Feasibility gate: needs ~{g.estimated_effort_hours:g} h, team has "
                        f"{hours:g} h (gap {gap:g} h)."], "NO-GO"
    if not gates["risk"]:
        return result, [f"Risk gate: {g.risk_blocker}"], "NO-GO"
    if not gates["duplicate"]:
        return result, [f"Duplicate gate: same core product as {g.duplicate_product}."], "NO-GO"
    return result, [], None


def decide(req: VerdictRequest, cfg: VerdictConfig) -> Verdict:
    scores = _by_dim(req.scores)
    weights = cfg.weights[req.profile.goal]
    values = {d: scores[d].score for d in DIMENSIONS}
    conf = round(confidence(req.scores, req.evidence.n_sources), 4)
    gates, reasons, label = _gates(req, values, cfg)
    missing = [d.value for d in DIMENSIONS if not scores[d].evidence_ids and scores[d].confidence == 0]
    coverage = sum(weights[d.value] for d in DIMENSIONS if d.value not in missing) / 100
    known = [d for d in FLOOR_DIMS if d.value not in missing] or list(DIMENSIONS)
    weakest = min(known, key=lambda d: (values[d], DIMENSIONS.index(d)))

    score: float | None = None
    sens: dict[str, object] = {}
    stability: Stability = "STABLE"
    whatif: list[WhatIfChange] = []
    if label is None:
        if missing and coverage < cfg.min_coverage:
            label = "INSUFFICIENT_EVIDENCE"
            score = None
            for gate, needs in GATE_NEEDS.items():  # a gate nobody could check did not "pass"
                if needs.value in missing:
                    del gates[gate]
            reasons.append(f"No evidence-backed score for: {', '.join(missing)}.")
        elif conf < cfg.min_confidence:
            label = "INSUFFICIENT_EVIDENCE"
            reasons.append(f"Confidence {conf:.2f} is below {cfg.min_confidence:g}.")
        else:
            if missing:  # partial evidence: score what we have; an abstention is not a zero
                weights = {k: (v / coverage if k not in missing else 0.0) for k, v in weights.items()}
                reasons.append(f"Partial evidence: {', '.join(missing)} abstained; "
                               f"weights renormalized over the other dimensions.")
            label, score = classify(values, weights, cfg)
            if label == "PIVOT":
                reasons.append(f"Weakest dimension: {weakest.value}.")
            elif label == "NO-GO":
                reasons.append(f"Score {score:.1f} is below T_no {cfg.t_no:g}.")
            sens = sensitivity(values, weights, scores, label, cfg)
            if sens["flipped"]:
                stability = "BORDERLINE"
            if not (label == "GO" and stability == "STABLE"):
                whatif = what_would_make_go(values, weights, scores, cfg)

    rubrics = ",".join(sorted({s.rubric_version for s in req.scores if s.rubric_version}))
    return Verdict(
        idea_id=req.idea_id, version=req.version, run_id=req.run_id, verdict=label,
        stability=stability, score=None if score is None else round(score, 2), confidence=conf,
        gates=gates, reasons=reasons, weights=weights,
        thresholds={"T_go": cfg.t_go, "T_no": cfg.t_no, "floor": cfg.floor},
        scores=req.scores, weakest_dimension=weakest, what_would_make_go=whatif,
        sensitivity=sens,
        versions={"engine": ENGINE_VERSION, "profile_weights": cfg.version, "rubrics": rubrics},
    )
