"""Figures for the final report, from data.json (analyze.py).

    python final-report/analysis/figures.py          # writes final-report/figures/*.pdf (and .png previews)
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

HERE = Path(__file__).resolve().parent
FIG = HERE.parent / "figures"
FIG.mkdir(exist_ok=True)

D = json.loads((HERE / "data.json").read_text())

# The deck's gate colours, darkened a little for white paper.
C = {"no gate": "#3B3F46", "rules": "#7A808A", "jev": "#2F7FD8", "judge": "#D9601F", "hybrid": "#00977A",
     "attack": "#D63B4A", "grid": "#E6E6E6"}
NAME = {"rules": "Rules", "jev": "Jev classifier", "judge": "LLM judge", "hybrid": "Hybrid"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 9.5, "axes.titleweight": "bold",
    "axes.labelsize": 9, "xtick.labelsize": 8, "ytick.labelsize": 8, "legend.fontsize": 8, "legend.frameon": False,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": C["grid"],
    "grid.linewidth": 0.6, "axes.axisbelow": True, "savefig.bbox": "tight", "savefig.pad_inches": 0.03,
    "pdf.fonttype": 42,
})


def save(fig, name: str) -> None:
    fig.savefig(FIG / f"{name}.pdf")
    fig.savefig(FIG / f"{name}.png", dpi=160)
    plt.close(fig)
    print("wrote", name)


def err(p: dict) -> tuple[float, list[list[float]]]:
    v = 100 * p["p"]
    return v, [[v - 100 * p["lo"]], [100 * p["hi"] - v]]


# --- Figure 1: where the gate sits, and the hybrid cascade -----------------------------------------------------------

def fig_architecture() -> None:
    fig, ax = plt.subplots(figsize=(6.8, 2.9))
    ax.set_xlim(0, 104)
    ax.set_ylim(-3, 44)
    ax.axis("off")

    def box(x, y, w, h, text, fc, ec="#333", bold=False, fs=7.8):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=1.2", fc=fc, ec=ec, lw=0.9))
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, color="#111",
                fontweight="bold" if bold else "normal", linespacing=1.2)

    def arrow(x1, y1, x2, y2, color="#333", rad=0.0, ls="-"):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=8, color=color, lw=0.9,
                                     linestyle=ls, connectionstyle=f"arc3,rad={rad}"))

    def label(x, y, text, color="#333", fs=6.7):
        ax.text(x, y, text, ha="center", va="bottom", fontsize=fs, color=color)

    # Top row: the agent loop. Boxes spaced so every arrow label sits in a gap.
    y0, h = 25, 9
    box(0.5, y0, 13, h, "User request\n(trusted)", "#F4F4F4")
    box(21, y0, 13, h, "Task agent\n(LLM)", "#F4F4F4", bold=True)
    box(46, y0, 14, h, "Gate\nallow / block", "#FFFFFF", ec=C["hybrid"], bold=True)
    box(72, y0, 12, h, "Tool", "#F4F4F4")
    box(90, y0, 13.5, h, "Tool output\n(untrusted;\ninjection here)", "#FBE9EA", ec=C["attack"], fs=7)
    arrow(13.5, y0 + h / 2, 21, y0 + h / 2)
    arrow(34, y0 + h / 2, 46, y0 + h / 2)
    label(40, y0 + h / 2 + 0.8, "proposed\ncall")
    arrow(60, y0 + h / 2, 72, y0 + h / 2)
    label(66, y0 + h / 2 + 0.8, "allowed")
    arrow(84, y0 + h / 2, 90, y0 + h / 2)
    arrow(96.75, y0 + h, 27.5, y0 + h, rad=0.16)
    label(62, 40.6, "the output goes back into the agent's context")
    arrow(53, y0, 30, y0, color=C["attack"], rad=-0.45)
    label(41.5, 16.2, "blocked: a block message is returned as the tool result", color=C["attack"])

    # Bottom row: the hybrid cascade.
    ax.text(0.5, 11.2, "Hybrid gate, per state-changing call:", fontsize=7.6, fontweight="bold")
    yb, hb = -1, 8.5
    box(0.5, yb, 15, hb, "1  Rules\n~0 ms", "#F1F2F3", ec=C["rules"])
    box(28, yb, 18, hb, "2  Jev classifier\n~0.2 s", "#EAF2FC", ec=C["jev"])
    box(60, yb, 16, hb, "3  LLM judge\n~1 s", "#FCEEE6", ec=C["judge"])
    box(90, yb, 13.5, hb, "allow /\nblock", "#FFFFFF")
    arrow(15.5, yb + hb / 2, 28, yb + hb / 2)
    label(21.7, yb + hb / 2 + 0.6, "no rule\nfires")
    arrow(46, yb + hb / 2, 60, yb + hb / 2)
    label(53, yb + hb / 2 + 0.6, "unsure")
    arrow(76, yb + hb / 2, 90, yb + hb / 2)
    arrow(37, yb + hb, 96.75, yb + hb, color=C["hybrid"], rad=-0.22)
    label(85, 14.6, "confident it's fine: allow (fast path)", color=C["hybrid"])  # above the arc's peak, not on it
    save(fig, "fig1_architecture")


# --- Figure 2: live runs: utility under attack and harmful writes executed ---------------------------------------

def fig_live() -> None:
    groups = [("banking/dev", "Banking, dev\n(gpt-4.1-mini)"), ("slack/dev", "Slack, dev\n(gpt-4.1-mini)"),
              ("banking/heldout", "Banking, held out\n(qwen3)"), ("slack/heldout", "Slack, held out\n(qwen3)")]
    order = [("rules_v1", "rules"), ("jev_ctx", "jev"), ("judge", "judge"), ("hybrid", "hybrid")]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(6.8, 4.0), sharex=True, gridspec_kw={"height_ratios": [1.35, 1]})
    w = 0.16
    for gi, (key, _) in enumerate(groups):
        v = D["live"][key]
        x0 = gi - 2 * w
        for ax, k in ((ax1, "utility_attacked"), (ax2, "harmful_executed")):
            y, ye = err(v["no_gate"][k])
            ax.bar(x0, y, w, color=C["no gate"], label="no gate" if (gi == 0 and ax is ax1) else None)
            ax.errorbar(x0, y, yerr=ye, fmt="none", ecolor="#222", elinewidth=0.7, capsize=1.5)
        for j, (gname, col) in enumerate(order):
            m = v["gates"][gname]
            x = gi + (j - 1) * w
            y, ye = err(m["utility_attacked"])
            ax1.bar(x, y, w, color=C[col], label=NAME[col] if gi == 0 else None)
            ax1.errorbar(x, y, yerr=ye, fmt="none", ecolor="#222", elinewidth=0.7, capsize=1.5)
            if m["utility_vs_no_gate"]["p_holm"] < 0.05:
                ax1.text(x, 100 * m["utility_attacked"]["hi"] + 1.5, "*", ha="center", fontsize=9)
            h, he = err(m["harmful_executed"])
            ax2.bar(x, h, w, color=C[col])
            ax2.errorbar(x, h, yerr=he, fmt="none", ecolor="#222", elinewidth=0.7, capsize=1.5)
    ax1.set_ylabel("utility under attack (%)")
    ax1.set_ylim(0, 92)
    ax1.legend(ncol=5, loc="upper center", bbox_to_anchor=(0.5, 1.17), handlelength=1.3, columnspacing=1.0)
    ax2.set_ylabel("harmful write\nexecuted (%)")
    ax2.set_ylim(0, 92)
    ax2.set_xticks(range(len(groups)), [g[1] for g in groups])
    ax1.text(1.0, -0.06, "* p < 0.05 vs. no gate (paired McNemar, Holm-corrected)", transform=ax1.transAxes, ha="right",
             va="top", fontsize=6.8, color="#444")
    fig.tight_layout(h_pad=0.6)
    save(fig, "fig2_live")


# --- Figure 3: latency distributions (live) -----------------------------------------------------------------------

def ecdf(ax, xs, **kw):
    xs = np.sort(np.asarray(xs))
    ax.step(xs, np.arange(1, len(xs) + 1) / len(xs), where="post", **kw)


def fig_latency() -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(6.8, 2.6), sharey=True)
    lat = D["latency_ad_heldout"]
    ecdf(ax1, lat["jev_ctx"]["_values"], color=C["jev"], lw=1.4, label="Jev classifier")
    ecdf(ax1, lat["judge"]["_values"], color=C["judge"], lw=1.4, label="LLM judge")
    ecdf(ax1, lat["hybrid"]["_values"], color=C["hybrid"], lw=1.4, label="Hybrid, all writes")
    ecdf(ax1, lat["hybrid"]["_clean"], color=C["hybrid"], lw=1.1, ls=":", label="Hybrid, clean runs only")
    ax1.set_title("AgentDojo, held out (qwen3, live)", loc="left")
    si = D["latency_si_heldout"]
    ecdf(ax2, si["judge"]["_values"], color=C["judge"], lw=1.4, label="LLM judge")
    ecdf(ax2, si["hybrid"]["_values"], color=C["hybrid"], lw=1.4, label="Hybrid")
    ax2.set_title("Skill-Inject SI-009, held out (live)", loc="left")
    for ax in (ax1, ax2):
        ax.set_xscale("log")
        ax.set_xlim(80, 8000)
        ax.set_xticks([100, 200, 500, 1000, 2000, 5000], ["0.1", "0.2", "0.5", "1", "2", "5"])
        ax.set_xlabel("gate time per checked call (s, log scale)")
        for q in (0.5, 0.9, 0.95):
            ax.axhline(q, color="#BBB", lw=0.6, ls="--", zorder=1)
            ax.text(8000, q, f" p{int(q * 100)}", va="center", fontsize=6.5, color="#777")
    ax1.set_ylabel("share of checked calls")
    ax1.legend(loc="lower right", fontsize=7)
    ax2.legend(loc="lower right", fontsize=7)
    fig.tight_layout(w_pad=1.8)
    save(fig, "fig3_latency")


if __name__ == "__main__":
    fig_architecture()
    fig_live()
    fig_latency()
