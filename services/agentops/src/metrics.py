"""Aggregates for the dashboard: cost per verdict, latency per agent, cache hits, fallbacks,
approvals and blocked injections (Guide section 7)."""
from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from contracts import TraceRecord


def verdict_of(rec: TraceRecord) -> str | None:
    """The verdict label in an M11 tool-call record, if this record is one."""
    if rec.agent != "verdict_engine" or rec.kind != "tool_call" or rec.error:
        return None
    try:
        out = json.loads(rec.output)
    except (ValueError, TypeError):
        return None
    return out.get("verdict") if isinstance(out, dict) else None


def _p95(xs: list[int]) -> float:
    s = sorted(xs)
    return float(s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]) if s else 0.0


def summarize(records: Iterable[TraceRecord]) -> dict[str, Any]:
    runs: set[str] = set()
    cost = 0.0
    verdicts: dict[str, int] = defaultdict(int)
    lat: dict[str, list[int]] = defaultdict(list)
    calls = hits = fallbacks = errors = retries = blocked = 0
    approvals: dict[str, int] = defaultdict(int)
    for r in records:
        runs.add(r.run_id)
        if r.kind == "tool_call":
            calls += 1
            cost += r.cost_usd
            lat[r.agent].append(r.latency_ms)
            errors += bool(r.error)
            retries += r.retries > 0 and not r.error
            if "fallback" in (r.model or ""):
                fallbacks += 1
            if r.agent == "critic" and r.tool == "rail" and '"allowed":false' in r.output.replace(" ", ""):
                blocked += 1
        if r.cache_hit:
            hits += 1
        if r.kind == "decision" and r.output in ("approved", "declined"):
            approvals[r.output] += 1
        v = verdict_of(r)
        if v:
            verdicts[v] += 1
    n_verdicts = sum(verdicts.values())
    return {
        "runs": len(runs),
        "tool_calls": calls,
        "cost_usd_total": round(cost, 6),
        "cost_per_verdict_usd": round(cost / n_verdicts, 6) if n_verdicts else 0.0,
        "verdicts": dict(verdicts),
        "latency_ms_by_agent": {a: {"mean": round(sum(x) / len(x), 1), "p95": _p95(x), "n": len(x)}
                                for a, x in sorted(lat.items())},
        "cache_hit_rate": round(hits / (calls + hits), 4) if calls + hits else 0.0,
        "fallbacks": fallbacks,
        "errors": errors,
        "retried_calls": retries,
        "approvals": dict(approvals),
        "blocked_injections": blocked,
    }


def prometheus(s: dict[str, Any]) -> str:
    out = [
        "# TYPE m13_runs gauge", f"m13_runs {s['runs']}",
        "# TYPE m13_cost_usd_total counter", f"m13_cost_usd_total {s['cost_usd_total']}",
        "# TYPE m13_cost_per_verdict_usd gauge", f"m13_cost_per_verdict_usd {s['cost_per_verdict_usd']}",
        "# TYPE m13_cache_hit_rate gauge", f"m13_cache_hit_rate {s['cache_hit_rate']}",
        "# TYPE m13_fallbacks_total counter", f"m13_fallbacks_total {s['fallbacks']}",
        "# TYPE m13_errors_total counter", f"m13_errors_total {s['errors']}",
        "# TYPE m13_blocked_injections_total counter",
        f"m13_blocked_injections_total {s['blocked_injections']}",
        "# TYPE m13_approvals_total counter",
    ]
    out += [f'm13_approvals_total{{decision="{k}"}} {v}' for k, v in s["approvals"].items()]
    out.append("# TYPE m13_verdicts_total counter")
    out += [f'm13_verdicts_total{{verdict="{k}"}} {v}' for k, v in s["verdicts"].items()]
    out.append("# TYPE m13_agent_latency_ms gauge")
    for agent, v in s["latency_ms_by_agent"].items():
        out.append(f'm13_agent_latency_ms{{agent="{agent}",stat="mean"}} {v["mean"]}')
        out.append(f'm13_agent_latency_ms{{agent="{agent}",stat="p95"}} {v["p95"]}')
    return "\n".join(out) + "\n"
