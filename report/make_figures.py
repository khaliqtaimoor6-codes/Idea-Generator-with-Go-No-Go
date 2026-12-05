# ruff: noqa: E501
"""Figures for report.pdf, drawn from data in the repo (nothing typed in by hand).

    python report/make_figures.py [eval/results/tuning.json]

Writes report/figures/*.png.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "report" / "figures"
BLUE, ORANGE, INK, INK2, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
SEQ = ["#ffffff", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
plt.rcParams.update({"font.family": "Segoe UI", "font.size": 9, "text.color": INK, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.edgecolor": GRID})


def finetune() -> None:
    d = json.loads((ROOT / "jobs/finetune/results/results.json").read_text(encoding="utf-8"))
    metrics = [("valid_json_rate", "Valid JSON"), ("abstain_agreement", "Abstains when the label abstains"),
               ("within_1_rate", "Score within 1 of the label"), ("real_evidence_id_rate", "Cites only real evidence ids")]
    fig, ax = plt.subplots(figsize=(6.4, 2.6), dpi=200)
    h = 0.36
    for i, (key, _) in enumerate(metrics):
        y = len(metrics) - 1 - i
        for off, model, color in ((h / 2 + 0.02, "base", BLUE), (-h / 2 - 0.02, "fine_tuned", ORANGE)):
            v = d[model][key]
            ax.barh(y + off, v, height=h, color=color, edgecolor="white", linewidth=1)
            ax.text(v + 0.01, y + off, f"{v:.2f}", va="center", fontsize=8, color=INK)
    ax.set_yticks(range(len(metrics)), [m[1] for m in reversed(metrics)])
    ax.set_xlim(0, 1.12)
    ax.xaxis.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(left=False)
    ax.set_xlabel(f"rate on {d['base']['n']} held-out (idea, dimension) pairs (higher is better)")
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=BLUE, label="Base Qwen2.5-1.5B"), Patch(color=ORANGE, label="Fine-tuned (QLoRA)")],
              loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=2, frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "finetune.png")


def confusion(tuning: Path) -> None:
    t = json.loads(tuning.read_text(encoding="utf-8"))
    labels = t["labels"]
    short = {"INSUFFICIENT_EVIDENCE": "INSUFF."}
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.1), dpi=200)
    vmax = max(max(r.values()) for k in ("before", "after") for r in t[k]["confusion"].values())
    for ax, key in zip(axes, ("before", "after"), strict=True):
        m = t[key]["confusion"]
        st = t[key]["settings"]
        for i, h in enumerate(labels):
            for j, s in enumerate(labels):
                v = m[h][s]
                color = SEQ[min(len(SEQ) - 1, round(v / max(1, vmax) * (len(SEQ) - 1)))]
                ax.add_patch(plt.Rectangle((j, i), 0.96, 0.96, color=color))
                ax.text(j + 0.48, i + 0.5, str(v), ha="center", va="center", fontsize=9,
                        color="white" if v / max(1, vmax) > 0.5 else INK, fontweight="bold" if i == j else "normal")
        ax.set_xlim(0, len(labels))
        ax.set_ylim(len(labels), 0)
        ax.set_xticks([k + 0.48 for k in range(len(labels))], [short.get(x, x) for x in labels], fontsize=7.5)
        ax.set_yticks([k + 0.5 for k in range(len(labels))], [short.get(x, x) for x in labels], fontsize=7.5)
        ax.tick_params(length=0)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_xlabel("system verdict")
        acc = t[key]["agreement"]["accuracy"]
        ax.set_title(f"{key.capitalize()}: T_go {st['t_go']:g}, T_no {st['t_no']:g}, floor {st['floor']:g}, "
                     f"min conf {st['min_confidence']:g}\nagreement {acc:.0%}, false GO {t[key]['false_go']}",
                     fontsize=8, color=INK)
    axes[0].set_ylabel("human label")
    fig.tight_layout()
    fig.savefig(OUT / "confusion.png")


def box(ax, x, y, w, h, text, color="#f3f6fb", edge="#9dc8f7", size=7.2):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                facecolor=color, edgecolor=edge, linewidth=0.9))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size, color=INK)


def arrow(ax, x1, y1, x2, y2):
    ax.annotate("", (x2, y2), (x1, y1), arrowprops={"arrowstyle": "-|>", "color": INK2, "lw": 0.8,
                                                     "shrinkA": 1, "shrinkB": 1})


def architecture() -> None:
    fig, ax = plt.subplots(figsize=(7.2, 3.9), dpi=200)
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 6.6)
    ax.axis("off")
    ax.add_patch(FancyBboxPatch((0.1, 0.1), 11.8, 6.4, boxstyle="round,pad=0,rounding_size=0.15",
                                facecolor="none", edgecolor=GRID, linewidth=1, linestyle="--"))
    ax.text(0.3, 6.25, "k3d cluster, namespace idea-validator (default-deny NetworkPolicy)", fontsize=7, color=INK2)
    box(ax, 0.4, 4.9, 2.2, 0.8, "M1 UI + API gateway\n(JWT, ingress)")
    box(ax, 0.4, 3.6, 2.2, 0.8, "M2 Profile, session\n& cache (Postgres, Redis)")
    box(ax, 3.3, 4.2, 2.3, 1.1, "M3 Orchestrator\nstate machine,\nbudget, approvals", "#e8f1fc", BLUE, 7.6)
    box(ax, 6.4, 5.2, 2.4, 0.75, "M8 Idea agents (Discover)")
    box(ax, 6.4, 4.2, 2.4, 0.75, "M6 KB hybrid search\n(Qdrant + keyword, RRF)")
    box(ax, 6.4, 3.2, 2.4, 0.75, "M7 Niche & trend")
    box(ax, 6.4, 2.2, 2.4, 0.75, "M9 Four scorers\n(6 dimensions)")
    box(ax, 9.4, 2.2, 2.3, 0.75, "M10 Model server\nfine-tuned GGUF, llama.cpp", "#fff1e8", ORANGE)
    box(ax, 6.4, 1.2, 2.4, 0.75, "M12 Critic & guardrails")
    box(ax, 3.3, 1.9, 2.3, 1.1, "M11 Verdict engine\ngates, weights,\nthresholds, what-if", "#e8f1fc", BLUE, 7.6)
    box(ax, 9.4, 4.2, 2.3, 0.75, "M6i Ingestion\n(dedupe, chunk, card_id)")
    box(ax, 9.4, 5.2, 2.3, 0.75, "M4 Scouts (nightly CronJob)")
    box(ax, 9.4, 3.2, 2.3, 0.75, "M5 Tool layer\nonly internet exit", "#fff6dd", "#f2a600")
    box(ax, 0.4, 1.6, 2.2, 1.2, "M13 AgenticOps\ntraces, dashboard,\ndrift, eval")
    box(ax, 0.4, 0.35, 11.2, 0.6, "M14 Platform: GitHub Actions (lint, test, docker start check)  ·  Jenkins "
                                  "(build, push, deploy, smoke, eval)  ·  rollback", "#f7f7f7", GRID, 7)
    arrow(ax, 1.5, 4.9, 1.5, 4.4)
    arrow(ax, 2.6, 5.3, 3.3, 4.9)
    for y in (5.55, 4.55, 3.55, 2.55, 1.55):
        arrow(ax, 5.6, 4.75, 6.4, y)
    arrow(ax, 4.45, 4.2, 4.45, 3.0)
    arrow(ax, 8.8, 2.57, 9.4, 2.57)
    arrow(ax, 10.55, 5.2, 10.55, 4.95)  # scouts -> ingestion
    arrow(ax, 9.4, 4.57, 8.8, 4.57)  # ingestion -> KB snapshot
    ax.annotate("", (11.65, 3.6), (11.65, 5.55), arrowprops={"arrowstyle": "-|>", "color": INK2, "lw": 0.8,
                "linestyle": "--", "connectionstyle": "arc3,rad=-0.4"})  # scouts fetch through M5
    ax.text(11.82, 3.0, "to internet", fontsize=6.5, color=INK2, rotation=90, va="center")
    arrow(ax, 3.3, 4.4, 2.6, 2.4)
    fig.tight_layout()
    fig.savefig(OUT / "architecture.png")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    finetune()
    architecture()
    if len(sys.argv) > 1:
        confusion(Path(sys.argv[1]))
    print("figures in", OUT)
