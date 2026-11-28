"""M13 AgenticOps service: trace store, metrics, dashboard, registry and drift report."""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse

from contracts import TraceRecord
from src import drift, registry
from src.metrics import prometheus, summarize
from src.store import TraceStore

DASHBOARD = """<!doctype html><html><head><meta charset="utf-8"><title>AgenticOps</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font:14px system-ui;margin:24px;max-width:960px}table{border-collapse:collapse;width:100%}
td,th{border-bottom:1px solid #ddd;padding:6px;text-align:left}.k{font-size:26px;font-weight:600}
.g{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:16px 0}
.c{border:1px solid #ddd;border-radius:8px;padding:12px}</style></head><body>
<h1>AgenticOps</h1><div class="g" id="kpi"></div><h2>Latency per agent (ms)</h2>
<table id="lat"><tr><th>Agent</th><th>Mean</th><th>p95</th><th>Calls</th></tr></table>
<h2>Verdicts</h2><table id="ver"></table>
<script>
async function load(){const s=await (await fetch('stats')).json();
const k=[['Runs',s.runs],['Cost per verdict ($)',s.cost_per_verdict_usd],['Total cost ($)',s.cost_usd_total],
['Cache hit rate',(s.cache_hit_rate*100).toFixed(1)+'%'],['Fallbacks',s.fallbacks],['Errors',s.errors],
['Approved',s.approvals.approved||0],['Declined',s.approvals.declined||0],
['Blocked injections',s.blocked_injections]];
document.getElementById('kpi').innerHTML=k.map(([n,v])=>
`<div class=c><div>${n}</div><div class=k>${v}</div></div>`).join('');
const L=document.getElementById('lat');L.innerHTML=L.rows[0].outerHTML+Object.entries(s.latency_ms_by_agent)
.map(([a,v])=>`<tr><td>${a}</td><td>${v.mean}</td><td>${v.p95}</td><td>${v.n}</td></tr>`).join('');
document.getElementById('ver').innerHTML=Object.entries(s.verdicts).map(([a,v])=>`<tr><td>${a}</td><td>${v}</td></tr>`).join('');}
load();setInterval(load,5000);
</script></body></html>"""


def create_app(trace_dir: str | None = None, repo_root: str | None = None,
               kb_url: str | None = None, reports_dir: str | None = None) -> FastAPI:
    store = TraceStore(trace_dir or os.environ.get("TRACE_DIR") or "/data/traces")
    root = Path(repo_root or os.environ.get("REGISTRY_ROOT") or "/app")
    kb = kb_url if kb_url is not None else os.environ.get("KB_URL", "")
    reports = Path(reports_dir or os.environ.get("REPORTS_DIR") or "/data/reports")
    app = FastAPI(title="agentops")
    app.state.store = store

    @app.post("/trace", status_code=201)
    def write_trace(rec: TraceRecord) -> dict[str, bool]:
        try:
            store.append(rec)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        return {"ok": True}

    @app.get("/runs/{run_id}/trace", response_model=list[TraceRecord])
    def read_trace(run_id: str) -> list[TraceRecord]:
        try:
            recs = store.get(run_id)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        if not recs:
            raise HTTPException(404, "no trace for this run")
        return recs

    @app.get("/runs")
    def list_runs() -> list[dict[str, Any]]:
        out = []
        for rid in store.run_ids():
            recs = store.get(rid)
            s = summarize(recs)
            out.append({"run_id": rid, "steps": len(recs), "cost_usd": s["cost_usd_total"],
                        "verdicts": s["verdicts"], "errors": s["errors"],
                        "latency_ms": sum(r.latency_ms for r in recs if r.kind == "tool_call")})
        return out

    @app.get("/stats")
    def stats() -> dict[str, Any]:
        return summarize(store.all())

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics() -> str:
        return prometheus(summarize(store.all()))

    @app.get("/dashboard", response_class=HTMLResponse)
    def dashboard() -> str:
        return DASHBOARD

    @app.get("/registry")
    def get_registry() -> dict[str, Any]:
        try:
            return registry.scan(root / "rubrics", root / "prompts")
        except ValueError as e:
            raise HTTPException(500, str(e)) from e

    @app.get("/drift")
    async def get_drift(window_days: int = 7, save: bool = False) -> dict[str, Any]:
        kb_stats: dict[str, Any] = {}
        if kb:
            try:
                async with httpx.AsyncClient(timeout=10) as c:
                    r = await c.get(kb.rstrip("/") + "/stats")
                    r.raise_for_status()
                    kb_stats = r.json()
            except httpx.HTTPError as e:
                kb_stats = {"error": f"kb stats unavailable: {type(e).__name__}"}
        rep = drift.report(store.all(), datetime.now(UTC), window_days, kb_stats)
        if save:
            reports.mkdir(parents=True, exist_ok=True)
            name = f"drift-{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
            (reports / name).write_text(json.dumps(rep, indent=2))
            rep["saved_as"] = name
        return rep

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, str]:
        if not os.access(store.dir, os.W_OK):
            raise HTTPException(503, "trace volume not writable")
        return {"status": "ready"}

    return app

