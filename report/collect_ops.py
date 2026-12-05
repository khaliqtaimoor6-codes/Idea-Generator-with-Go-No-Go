# ruff: noqa: E501
"""AgenticOps numbers for one eval run: pulls each run's trace from M13 and aggregates it.

    python report/collect_ops.py eval/results/eval-<ts>.json http://localhost:18002 http://localhost:18003 out.json

(the last URL is M6 KB, for card counts). Only the runs in that eval file are counted, so earlier
stub-mode runs in M13 do not leak into the report.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx


def main() -> int:
    ev_path, ops, kb, out = Path(sys.argv[1]), sys.argv[2].rstrip("/"), sys.argv[3].rstrip("/"), Path(sys.argv[4])
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    run_ids = [r["verdict"]["run_id"] for r in ev["items"] if r.get("verdict")]
    lat: dict[str, list[float]] = {}
    err_by: dict[str, int] = {}
    cost = fallbacks = errors = retried = hits = calls = 0.0
    with httpx.Client(timeout=30) as c:
        for rid in run_ids:
            res = c.get(f"{ops}/runs/{rid}/trace")
            if res.status_code != 200:
                continue
            for t in res.json():
                if t["kind"] in ("tool_call", "llm_call"):
                    calls += 1
                    hits += bool(t.get("cache_hit"))
                    lat.setdefault(t["agent"], []).append(float(t.get("latency_ms") or 0))
                cost += float(t.get("cost_usd") or 0)
                fallbacks += "fallback" in str(t.get("model") or "")
                if t.get("error"):
                    errors += 1
                    key = f"{t['agent']}.{t.get('tool') or t['kind']}"
                    err_by[key] = err_by.get(key, 0) + 1
                retried += int(t.get("retries") or 0) > 0
        stats = c.get(f"{kb}/stats").json()

    def p95(xs: list[float]) -> float:
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(0.95 * len(xs)))]

    blocked = sum(1 for r in ev["items"] if r["state"] == "rejected")
    result = {
        "runs": len(run_ids) + blocked, "cost_usd_total": round(cost, 4), "fallbacks": int(fallbacks),
        "errors": int(errors), "errors_by_step": err_by, "retried_calls": int(retried), "cache_hit_rate": round(hits / max(1, calls), 4),
        "blocked_injections": blocked,
        "latency_ms_by_agent": {a: {"mean": sum(v) / len(v), "p95": p95(v), "n": len(v)}
                                for a, v in lat.items() if any(v)},
        "kb": stats,
    }
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("latency_ms_by_agent", "kb")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
