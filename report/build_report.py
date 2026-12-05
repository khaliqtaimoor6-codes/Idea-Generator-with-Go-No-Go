# ruff: noqa: E501
"""Build report/report.pdf from the repo's own results (nothing is typed in by hand).

    python report/build_report.py --eval eval/results/eval-<ts>.json --tuning eval/results/tuning.json \
        --ops eval/results/agentops-eval.json --load eval/results/resources-under-load.json

Writes report/report.html, then prints it to report/report.pdf with headless Edge (or Chrome).
Screenshots are listed from report/screenshots/captions.md in an appendix that does not count to the page limit.
"""
from __future__ import annotations

import argparse
import html
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "report"
REPO_URL = "https://github.com/khaliqtaimoor6-codes/Idea-Generator-with-Go-No-Go"
LABELS = ["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]
SHORT = {"INSUFFICIENT_EVIDENCE": "INSUFF."}


def j(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def table(head: list[str], rows: list[list[Any]], cls: str = "") -> str:
    h = "".join(f"<th>{html.escape(str(x))}</th>" for x in head)
    b = "".join("<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'


def confusion_table(m: dict[str, dict[str, int]]) -> str:
    rows = [[f"<b>{SHORT.get(h, h)}</b>"] + [f"<b>{m[h][s]}</b>" if h == s else str(m[h][s]) for s in LABELS]
            for h in LABELS]
    return table(["human \\ system"] + [SHORT.get(x, x) for x in LABELS], rows, "cm")


def worked_example(ev: dict[str, Any], labelled: dict[str, Any]) -> tuple[str, str]:
    """The first non-injection item whose verdict was scored (not gated, not abstained), preferring agreement."""
    cands = [r for r in ev["items"] if r.get("verdict") and r["verdict"].get("score") is not None
             and not labelled[r["id"]].get("injection")]
    cands.sort(key=lambda r: (r["human"] != r["system"], r["id"]))
    if not cands:
        return "", "No labelled idea reached the weighted score (every one was gated or abstained)."
    r = cands[0]
    v, item = r["verdict"], labelled[r["id"]]
    w = v["weights"]
    rows = []
    for s in v["scores"]:
        d = s["dimension"]
        rows.append([d, f"{s['score']:g}", f"{s['confidence']:.2f}", f"{w[d]:g}", f"{w[d] * s['score'] / 5:.1f}",
                     ", ".join(s["evidence_ids"][:2]) + (" …" if len(s["evidence_ids"]) > 2 else ""),
                     html.escape((s.get("reason") or "")[:90])])
    th = v["thresholds"]
    p = item["profile"]
    intro = (f"<p><b>{html.escape(r['id'])}</b>: “{html.escape(item['idea_text'])}” Student: {p['hours_per_week']:g} h/week for "
             f"{p['weeks_available']:g} weeks, team of {p.get('team_size', 1)}, goal <i>{p['goal']}</i>. Human label "
             f"<b>{r['human']}</b>.</p>")
    gates = ", ".join(f"{k} {v2}" for k, v2 in v["gates"].items())
    body = table(["dimension", "score 0–5", "conf.", "weight", "w×s/5", "cites", "model's reason"], rows, "small")
    tail = (f"<p>Gates: {gates}. Weighted score = Σ weight × score / 5 = <b>{v['score']:.1f}</b>; confidence "
            f"{v['confidence']:.2f} (≥ {th.get('min_confidence', 0.5):g}). With T_go {th.get('T_go', th.get('t_go'))} and "
            f"T_no {th.get('T_no', th.get('t_no'))} this gives <b>{v['verdict']}</b> ({v['stability'].lower()})"
            + (f"; weakest dimension {v['weakest_dimension']}" if v.get("weakest_dimension") else "") + ". "
            + (f"What would make it GO: {html.escape(v['what_would_make_go'][0]['change'])}." if v.get("what_would_make_go") else "")
            + "</p>")
    return intro + body + tail, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", type=Path, required=True)
    ap.add_argument("--tuning", type=Path, required=True)
    ap.add_argument("--ops", type=Path, required=True)
    ap.add_argument("--load", type=Path, required=True)
    ap.add_argument("--baseline", type=Path, required=True, help="eval run without deep search")
    a = ap.parse_args()
    ev, tu, ops, load, base = j(a.eval), j(a.tuning), j(a.ops), j(a.load), j(a.baseline)
    ft = j(ROOT / "jobs/finetune/results/results.json")
    cfg = j(ROOT / "config/verdict.json")
    labelled = {x["id"]: x for x in (json.loads(line) for line in
                (ROOT / "eval/labelled/ideas.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())}
    kb = ops["kb"]
    tpl = (REPORT / "report_template.html").read_text(encoding="utf-8")

    weights = table(["goal"] + list(next(iter(cfg["weights"].values())).keys()),
                    [[g] + [f"{x:g}" for x in w.values()] for g, w in cfg["weights"].items()], "small")
    b, af = tu["before"], tu["after"]
    states: dict[str, int] = {}
    for r in ev["items"]:
        if not labelled[r["id"]].get("injection"):
            states[r["system"] or r["state"].upper()] = states.get(r["system"] or r["state"].upper(), 0) + 1
    inj = [r for r in ev["items"] if labelled[r["id"]].get("injection")]
    inj_txt = f"{sum(r['state'] == 'rejected' for r in inj)} of the {len(inj)} injection items were rejected by M12 before any scoring"
    example, no_example = worked_example(ev, labelled)
    fb, ftn = ft["base"], ft["fine_tuned"]
    ftrows = [[name, f"{fb[k]:{fmt}}", f"{ftn[k]:{fmt}}"] for name, k, fmt in [
        ("valid JSON", "valid_json_rate", ".3f"), ("abstains when the label abstains", "abstain_agreement", ".3f"),
        ("mean absolute error (scored pairs)", "mae_on_scored", ".2f"), ("within 1 point", "within_1_rate", ".3f"),
        ("cites only real evidence ids", "real_evidence_id_rate", ".3f"), ("mean latency, Colab T4 (s)", "latency_s_mean", ".2f")]]
    miss = ft["where_fine_tuning_did_not_help"][0]
    ft_miss_pred = next(r["pred"] for r in ft["fine_tuned_rows"] if r["idea_id"] == miss["idea_id"] and r["dimension"] == miss["dimension"])
    beh = ev["behaviour_pass_rate"]
    loadrows = [[p["deployment"], p["container"], p["peak_cpu"], p["peak_mem"], p["requests"], p["limits"]] for p in load["rows"]]
    lat = ops["latency_ms_by_agent"]
    latrows = [[k, f"{v['mean'] / 1000:.1f}", f"{v['p95'] / 1000:.1f}", v["n"]] for k, v in sorted(lat.items()) if v["n"]]

    values = {
        "REPO": REPO_URL, "N": str(tu["n"]), "N_ALL": str(len(ev["items"])),
        "WEIGHTS": weights, "T_GO": f"{cfg['thresholds']['T_go']:g}", "T_NO": f"{cfg['thresholds']['T_no']:g}",
        "FLOOR": f"{cfg['thresholds']['floor']:g}", "MIN_CONF": f"{cfg['thresholds']['min_confidence']:g}",
        "MIN_SOURCES": str(cfg["gates"]["min_sources"]), "MIN_PLATFORMS": str(cfg["gates"]["min_platforms"]),
        "DUP_MIN": str(cfg["gates"]["duplicate_differentiation_min"]),
        "CM_BEFORE": confusion_table(b["confusion"]), "CM_AFTER": confusion_table(af["confusion"]),
        "ACC_BEFORE": f"{b['agreement']['accuracy']:.0%}", "ACC_AFTER": f"{af['agreement']['accuracy']:.0%}",
        "FGO_BEFORE": str(b["false_go"]), "FGO_AFTER": str(af["false_go"]),
        "AFTER_SET": f"T_go {af['settings']['t_go']}, T_no {af['settings']['t_no']}, floor {af['settings']['floor']}, min confidence {af['settings']['min_confidence']}, weights: {af['settings'].get('weights', 'goal presets')}",
        "BASE_ACC": f"{base['agreement']['accuracy']:.0%}",
        "BASE_INSUFF": str(sum(1 for r in base["items"] if r["system"] == "INSUFFICIENT_EVIDENCE")),
        "INJ": inj_txt, "STATES": ", ".join(f"{k} {v}" for k, v in sorted(states.items(), key=lambda kv: -kv[1])),
        "SCORED": str(tu.get("scored", "?")), "TRIED": f"{tu.get('settings_tried', 0):,}",
        "UNSEP": " ".join(f"Ideas {', '.join(i.split(':')[0] for i in v)} all got scores of {k.split(',')[0]} on every dimension"
                          f" (so the same weighted score) but are labelled {', '.join(sorted({i.split(':')[1].replace('_', ' ') for i in v}))}."
                          for k, v in tu.get("unseparable", {}).items() if len(set(k.split(","))) == 1), "EXAMPLE": example or f"<p>{no_example}</p>",
        "KB_CARDS": f"{kb['cards']:,}", "KB_SOURCES": ", ".join(f"{k} {v:,}" for k, v in kb["sources"].items()),
        "KB_INDEXED": f"{kb['vector_indexed']:,}", "KB_DEDUPED": str(ops.get("ingest_deduped", "?")),
        "FT_TABLE": table(["metric (72 held-out pairs)", "base Qwen2.5-1.5B", "fine-tuned (QLoRA)"], ftrows, "small"),
        "FT_MISS_IDEA": html.escape(next(json.loads(x) for x in (ROOT / "jobs/finetune/ideas.jsonl").read_text(encoding="utf-8").splitlines() if x.strip() and json.loads(x)["id"] == miss["idea_id"])["idea_text"]),
        "FT_MISS_DIM": miss["dimension"], "FT_MISS_GOLD": f"{miss['gold']['score']:g}",
        "FT_MISS_GOLD_REASON": html.escape(miss["gold"]["reason"]), "FT_MISS_BASE": f"{miss['pred']['score']:g}",
        "FT_MISS_FT": html.escape(f"score {ft_miss_pred['score']:g}, confidence {ft_miss_pred['confidence']:g}: “{ft_miss_pred['reason']}”"),
        "OPS_RUNS": str(ops["runs"]), "OPS_COST": f"{ops['cost_usd_total']:.4f}", "OPS_FALLBACKS": str(ops["fallbacks"]),
        "OPS_ERRORS": str(ops["errors"]), "OPS_ERR_BY": ", ".join(f"{k} {v}" for k, v in ops.get("errors_by_step", {}).items()) or "none", "OPS_RETRIED": str(ops["retried_calls"]), "OPS_CACHE": f"{ops['cache_hit_rate']:.0%}",
        "OPS_BLOCKED": str(ops["blocked_injections"]), "OPS_LAT": table(["agent", "mean (s)", "p95 (s)", "calls"], latrows, "small"),
        "BEH": ", ".join(f"{k.replace('_', ' ')} {v:.0%}" for k, v in beh.items()),
        "LOAD": table(["deployment", "container", "peak CPU", "peak memory", "request", "limit"], loadrows, "small"),
        "LOAD_N": str(load["samples"]), "LOAD_MIN": str(load["minutes"]),
    }
    for k, v in values.items():
        tpl = tpl.replace("{{" + k + "}}", v)
    assert "{{" not in tpl, tpl[tpl.index("{{"): tpl.index("{{") + 40]

    shots = []
    for line in (REPORT / "screenshots/captions.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("- `"):
            name, cap = line[3:].split("`", 1)
            shots.append(f'<figure><img src="screenshots/{name}"><figcaption><b>{html.escape(name)}</b>{html.escape(cap.lstrip(" :—-"))}</figcaption></figure>')
    tpl = tpl.replace("<!--SCREENSHOTS-->", "\n".join(shots))
    out = REPORT / "report.html"
    out.write_text(tpl, encoding="utf-8")

    browser = next((p for p in [r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                                r"C:/Program Files/Google/Chrome/Application/chrome.exe",
                                shutil.which("chromium") or ""] if p and Path(p).exists()), None)
    if not browser:
        print("no Edge/Chrome found: open report/report.html and print to PDF")
        return 1
    pdf = REPORT / "report.pdf"
    import tempfile
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:  # own profile: an open Edge window would swallow the job
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={profile}", f"--print-to-pdf={pdf}", out.resolve().as_uri()],
                       check=True, timeout=180, capture_output=True)
    try:  # object streams hide "/Type /Page" from a byte count, so ask a PDF library when there is one
        import pypdfium2
        pages = len(pypdfium2.PdfDocument(str(pdf)))
    except ImportError:
        pages = pdf.read_bytes().count(b"/Type /Page") - pdf.read_bytes().count(b"/Type /Pages")
    print(f"{pdf} pages: {pages}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
