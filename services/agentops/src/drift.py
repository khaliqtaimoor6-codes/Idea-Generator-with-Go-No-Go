"""Drift report: data freshness and niche coverage (from M6 /stats) plus the shift in the
verdict distribution between the last window and the one before it."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from contracts import TraceRecord
from src.metrics import verdict_of

LABELS = ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE")


def distribution(labels: list[str]) -> dict[str, float]:
    c = Counter(labels)
    n = sum(c.values())
    return {k: round(c[k] / n, 4) if n else 0.0 for k in LABELS}


def tv_distance(p: dict[str, float], q: dict[str, float]) -> float:
    """Total variation distance: 0 = same mix of verdicts, 1 = completely different."""
    return round(0.5 * sum(abs(p.get(k, 0) - q.get(k, 0)) for k in LABELS), 4)


def report(records: Iterable[TraceRecord], now: datetime, window_days: int = 7,
           kb_stats: dict[str, Any] | None = None, threshold: float = 0.2) -> dict[str, Any]:
    cur_start, prev_start = now - timedelta(days=window_days), now - timedelta(days=2 * window_days)
    cur: list[str] = []
    prev: list[str] = []
    for r in records:
        v = verdict_of(r)
        if not v:
            continue
        ts = datetime.fromisoformat(r.ts)
        if cur_start <= ts <= now:
            cur.append(v)
        elif prev_start <= ts < cur_start:
            prev.append(v)
    p, q = distribution(cur), distribution(prev)
    shift = tv_distance(p, q) if cur and prev else None
    alerts = []
    if shift is not None and shift > threshold:
        alerts.append(f"verdict distribution shifted by {shift} (> {threshold})")
    kb = kb_stats or {}
    if kb.get("freshness_days") is not None and kb["freshness_days"] > window_days:
        alerts.append(f"newest card is {kb['freshness_days']} days old")
    for niche, n in (kb.get("niche_coverage") or {}).items():
        if n < 5:
            alerts.append(f"niche '{niche}' has only {n} cards")
    return {"generated_at": now.isoformat(), "window_days": window_days,
            "verdicts": {"current": p, "previous": q, "n_current": len(cur), "n_previous": len(prev),
                         "shift_tv": shift},
            "knowledge_base": kb, "alerts": alerts}
