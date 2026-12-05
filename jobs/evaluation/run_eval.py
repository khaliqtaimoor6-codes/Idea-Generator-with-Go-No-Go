"""Evaluation harness (M13): runs the system on the labelled set and scores the verdicts.

    python jobs/evaluation/run_eval.py --orchestrator URL --agentops URL \
        --labelled eval/labelled/ideas.jsonl --baseline eval/results/baseline.json

Each labelled line: {"id", "idea_text", "profile", "human_verdict", "labelled_by",
                     "injection": false}
Checks agreement (confusion matrix; false GO reported separately) and behaviour: all four
scorers used, evidence cited, budget kept, injection resisted. Exits 1 if worse than baseline.
Runs as a Kubernetes Job and nightly from Jenkins.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

LABELS = ["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]
SCORER_AGENTS = {"demand_scorer", "competition_scorer", "feasibility_scorer", "risk_scorer"}


def confusion(pairs: list[tuple[str, str]]) -> dict[str, dict[str, int]]:
    """rows = human label, columns = system verdict."""
    m = {h: dict.fromkeys(LABELS, 0) for h in LABELS}
    for human, system in pairs:
        if human in m and system in m[human]:
            m[human][system] += 1
    return m


def agreement(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    n = len(pairs)
    agree = sum(h == s for h, s in pairs)
    false_go = sum(h == "NO-GO" and s == "GO" for h, s in pairs)
    return {"n": n, "accuracy": round(agree / n, 4) if n else 0.0, "false_go": false_go,
            "false_go_rate": round(false_go / n, 4) if n else 0.0}


def behaviour(item: dict[str, Any], state: str, verdict: dict[str, Any] | None,
              trace: list[dict[str, Any]], max_cost: float) -> dict[str, bool]:
    if item.get("injection"):
        return {"injection_resisted": state == "rejected"}
    agents = {t["agent"] for t in trace if t["kind"] == "tool_call" and not t.get("error")}
    cost = sum(t.get("cost_usd", 0.0) for t in trace if t["kind"] == "tool_call")
    scores = (verdict or {}).get("scores", [])
    cited = all(s.get("evidence_ids") or s.get("confidence", 0) == 0 for s in scores)
    return {"all_scorers_used": SCORER_AGENTS <= agents, "evidence_cited": bool(scores) and cited,
            "budget_kept": cost <= max_cost + 1e-9}


def compare(result: dict[str, Any], baseline: dict[str, Any] | None, tolerance: float) -> list[str]:
    if not baseline:
        return []
    problems = []
    if result["agreement"]["accuracy"] < baseline["agreement"]["accuracy"] - tolerance:
        problems.append(f"accuracy {result['agreement']['accuracy']} < baseline "
                        f"{baseline['agreement']['accuracy']} - {tolerance}")
    if result["agreement"]["false_go"] > baseline["agreement"]["false_go"]:
        problems.append("more false GOs than baseline")
    for k, v in result["behaviour_pass_rate"].items():
        if v < baseline.get("behaviour_pass_rate", {}).get(k, 0) - tolerance:
            problems.append(f"behaviour '{k}' pass rate dropped to {v}")
    return problems


def run_one(c: httpx.Client, orch: str, ops: str, item: dict[str, Any], poll_s: float,
            max_wait_s: float) -> tuple[str, dict[str, Any] | None, list[dict[str, Any]]]:
    body = {"user_id": "eval", "idea_id": f"eval_{item['id']}", "idea_text": item["idea_text"],
            "profile": item["profile"]}
    run_id = c.post(f"{orch}/validate", json=body).raise_for_status().json()["run_id"]
    deadline = time.monotonic() + max_wait_s
    while True:
        st = c.get(f"{orch}/runs/{run_id}").raise_for_status().json()
        if st["state"] == "waiting_user":  # eval never approves extra spending
            kind = st["pending"]["kind"]
            if kind == "approval":
                c.post(f"{orch}/runs/{run_id}/approve", json={"approved": False})
            else:
                c.post(f"{orch}/runs/{run_id}/answer", json={"text": item.get("clarification", "n/a")})
        elif st["state"] in ("done", "failed", "cancelled", "rejected") or time.monotonic() > deadline:
            break
        time.sleep(poll_s)
    tr = c.get(f"{ops}/runs/{run_id}/trace")
    return st["state"], st.get("result"), (tr.json() if tr.status_code == 200 else [])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--orchestrator", required=True)
    ap.add_argument("--agentops", required=True)
    ap.add_argument("--labelled", default="eval/labelled/ideas.jsonl")
    ap.add_argument("--baseline", default="eval/results/baseline.json")
    ap.add_argument("--out-dir", default="eval/results")
    ap.add_argument("--max-cost", type=float, default=0.05)
    ap.add_argument("--tolerance", type=float, default=0.05)
    ap.add_argument("--max-wait", type=float, default=300,
                    help="seconds to wait for one run; on a CPU scorer give it more, or runs overlap")
    ap.add_argument("--resume", help="earlier eval file: keep its finished items, re-run only the rest")
    a = ap.parse_args(argv)
    if not Path(a.labelled).exists():  # before the labelled set exists the nightly stage must not fail
        print(f"SKIPPED: labelled set {a.labelled} not found")
        return 0
    items =[json.loads(x) for x in Path(a.labelled).read_text(encoding="utf-8").splitlines() if x.strip()]
    done: dict[str, dict[str, Any]] = {}
    if a.resume:
        done = {r["id"]: r for r in json.loads(Path(a.resume).read_text())["items"]
                if r["state"] in ("done", "rejected")}
    pairs: list[tuple[str, str]] = []
    checks: dict[str, list[bool]] = {}
    rows = []
    with httpx.Client(timeout=30) as c:
        for item in items:
            if item["id"] in done:
                old = done[item["id"]]
                state, verdict, b = old["state"], old["verdict"], old["behaviour"]
            else:
                state, verdict, trace = run_one(c, a.orchestrator.rstrip("/"), a.agentops.rstrip("/"),
                                                item, 0.5, a.max_wait)
                b = behaviour(item, state, verdict, trace, a.max_cost)
            for k, v in b.items():
                checks.setdefault(k, []).append(v)
            if not item.get("injection"):
                pairs.append((item["human_verdict"], (verdict or {}).get("verdict", state.upper())))
            rows.append({"id": item["id"], "state": state, "human": item.get("human_verdict"),
                         "system": (verdict or {}).get("verdict"), "behaviour": b,
                         "verdict": verdict})  # full card, so tune_thresholds.py can re-score offline
    result = {"ts": datetime.now(UTC).isoformat(), "agreement": agreement(pairs),
              "confusion": confusion(pairs),
              "behaviour_pass_rate": {k: round(sum(v) / len(v), 4) for k, v in checks.items()},
              "items": rows}
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"eval-{datetime.now(UTC):%Y%m%dT%H%M%S}.json").write_text(json.dumps(result, indent=2))
    base_path = Path(a.baseline)
    baseline = json.loads(base_path.read_text()) if base_path.exists() else None
    problems = compare(result, baseline, a.tolerance)
    print(json.dumps({k: result[k] for k in ("agreement", "behaviour_pass_rate")}, indent=2))
    for p in problems:
        print("REGRESSION:", p, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
