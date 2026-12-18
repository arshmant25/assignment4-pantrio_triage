"""Draw the triage workflow (src/triage/workflow.py) as a figure for the report.

Output: deliverables/figures/workflow.png
Usage: python scripts/make_workflow_figure.py
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Patch

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deliverables" / "figures" / "workflow.png"

NAVY, CODE, HUMAN, OUTC = "#1F3864", "#E7ECF3", "#F4B183", "#DDEBD5"
EDGE, TXT = "#44546A", "#1A1A1A"


def box(ax, x, y, w, h, title, sub="", kind="code"):
    fill = {"llm": NAVY, "code": CODE, "human": HUMAN, "out": OUTC}[kind]
    fg = "white" if kind == "llm" else TXT
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=fill, ec=EDGE, lw=1.0))
    if sub:
        ax.text(x, y + 0.13, title, ha="center", va="center", color=fg, fontsize=9.5, weight="bold")
        ax.text(x, y - 0.17, sub, ha="center", va="center", color=fg, fontsize=7.6)
    else:
        ax.text(x, y, title, ha="center", va="center", color=fg, fontsize=9.5, weight="bold")


def arrow(ax, p, q, label="", rad=0.0, lx=0.0, ly=0.0, style="-|>"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=11, color=EDGE, lw=1.0,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))
    if label:
        ax.text((p[0] + q[0]) / 2 + lx, (p[1] + q[1]) / 2 + ly, label, fontsize=7.4, color=EDGE,
                ha="center", va="center", style="italic",
                bbox=dict(fc="white", ec="none", pad=0.6))


def main() -> None:
    fig, ax = plt.subplots(figsize=(6.6, 8.2))
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.1, 12.1)
    ax.axis("off")
    H = 0.72

    box(ax, 5, 11.4, 5.6, H, "Load ticket + injection screen", "regex heuristics + GPT OSS Safeguard 20B")
    box(ax, 5, 10.1, 5.2, H, "Intake agent", "signals, noise check  (tool: extract_signals)", "llm")
    for x, name, model in [(1.75, "Classifier A", "Gemma4 31B"), (5, "Classifier B", "Qwen3.8 27B"),
                           (8.25, "Classifier C", "Qwen3.6 35B-A3B")]:
        box(ax, x, 8.75, 2.9, H, name, model, "llm")
    box(ax, 5, 7.4, 5.2, H, "Join + majority vote + pre-gate", "agreement score = top_count / 3")
    box(ax, 3.1, 5.9, 3.6, H, "RCA agent (maker)", "runbook search, account record", "llm")
    box(ax, 7.6, 5.9, 3.6, H, "Auditor agent (checker)", "verify_quote, get_runbook", "llm")
    box(ax, 5, 4.4, 4.8, H, "Deterministic decision rule", "ANSWER / NOISE / DEFER + reason")
    box(ax, 8.1, 3.0, 3.4, H, "Human review", "workflow pauses (RequestInput)", "human")
    box(ax, 5, 1.65, 4.6, H, "Case Writer agent", "handoff note + customer reply draft", "llm")
    box(ax, 5, 0.35, 7.8, 0.6, "TriageResult  (customer reply is a DRAFT, never sent)", kind="out")

    top, bot = H / 2, -H / 2
    arrow(ax, (5, 11.4 + bot), (5, 10.1 + top))
    for x in (1.75, 5, 8.25):  # fan-out / fan-in
        arrow(ax, (5, 10.1 + bot), (x, 8.75 + top))
        arrow(ax, (x, 8.75 + bot), (5, 7.4 + top))
    arrow(ax, (4.0, 7.4 + bot), (3.1, 5.9 + top), "continue", lx=-0.35)
    arrow(ax, (4.9, 6.02), (5.8, 6.02))
    arrow(ax, (5.8, 5.78), (4.9, 5.78))
    ax.text(5.35, 6.42, "revise (max 1)", fontsize=7.4, color=EDGE, ha="center", style="italic")
    arrow(ax, (3.1, 5.9 + bot), (4.0, 4.4 + top), "no runbook", lx=-0.55)
    arrow(ax, (7.6, 5.9 + bot), (6.0, 4.4 + top), "audit done", lx=0.6)
    # skip path: pre-gate straight to the decision rule
    ax.plot([2.4, 0.45, 0.45], [7.4, 7.4, 4.4], color=EDGE, lw=1.0)
    arrow(ax, (0.45, 4.4), (2.6, 4.4))
    ax.text(0.22, 5.9, "skip: noise / injection / no majority / unknown", rotation=90, fontsize=7.4,
            color=EDGE, ha="center", va="center", style="italic")
    arrow(ax, (7.0, 4.4 + bot), (8.1, 3.0 + top), "DEFER", lx=0.35)
    arrow(ax, (5, 4.4 + bot), (5, 1.65 + top), "AUTO", lx=-0.4)
    arrow(ax, (8.1, 3.0 + bot), (6.6, 1.65 + top), "approve / override /\nescalate / close", lx=0.95, ly=-0.05)
    arrow(ax, (5, 1.65 + bot), (5, 0.35 + 0.3))

    ax.legend(handles=[Patch(fc=NAVY, ec=EDGE, label="LLM agent"), Patch(fc=CODE, ec=EDGE, label="Code (deterministic)"),
                       Patch(fc=HUMAN, ec=EDGE, label="Human")],
              loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=3, fontsize=7.5, frameon=False)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=220, bbox_inches="tight", facecolor="white")
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()
