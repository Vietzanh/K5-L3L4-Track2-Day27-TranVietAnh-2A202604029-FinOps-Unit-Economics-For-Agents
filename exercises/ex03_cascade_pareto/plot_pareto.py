"""Bài 3 · vẽ đường Pareto từ pareto.csv (cost per resolved vs resolution rate).

    python ex03_cascade_pareto/cascade.py        # sinh pareto.csv
    python ex03_cascade_pareto/plot_pareto.py    # sinh pareto.png
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, MultipleLocator  # noqa: E402

from _loader import load_impl  # noqa: E402

GATE = 0.90
SURFACE, TEXT, TEXT_2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
SERIES_1, SERIES_2 = "#257de0", "#f47230"  # palette slots 1-2 (blue, orange)


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]


def main(csv_path: str = "pareto.csv", out: str = "pareto.png") -> None:
    rows = load_rows(Path(csv_path))
    cascade = load_impl("ex03_cascade_pareto", "cascade")
    data = cascade.generate_eval_dataset()
    base = cascade.large_only(data)
    best = cascade.choose_threshold([dict(r) for r in rows], GATE)

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    fig, ax = plt.subplots(figsize=(9, 5.6), dpi=160)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)

    xs = [r["cost_per_resolved"] * 1000 for r in rows]  # $ per 1,000 resolved tickets
    ys = [r["resolution_rate"] * 100 for r in rows]

    # Eval gate: reference line (dashed, secondary text color), under the data.
    ax.axhline(GATE * 100, color=TEXT_2, lw=1.5, ls=(0, (6, 4)), zorder=1)
    ax.text(9.05, GATE * 100 + 0.35, "Eval gate 90%", color=TEXT_2, ha="right", va="bottom", fontsize=9)

    ax.plot(xs, ys, color=SERIES_1, lw=2, zorder=2)
    ax.scatter(xs, ys, s=64, color=SERIES_1, edgecolors=SURFACE, linewidths=2, zorder=3,
               label="Cascade Haiku → Sonnet (theo ngưỡng)")
    ax.scatter([base["cost_per_resolved"] * 1000], [base["resolution_rate"] * 100], s=90, marker="D",
               color=SERIES_2, edgecolors=SURFACE, linewidths=2, zorder=4, label="100% Sonnet (baseline)")

    # Selective direct labels: thresholds (0.0-0.3 coincide), chosen point, baseline.
    labels = {0.0: "0.0–0.3", 0.4: "0.4", 0.5: "0.5", 0.7: "0.7", 0.8: "0.8", 0.9: "0.9", 1.0: "1.0\n(đắt hơn\nbaseline)"}
    for r, x, y in zip(rows, xs, ys):
        th = round(r["threshold"], 1)
        if th in labels:
            ax.annotate(f"th {labels[th]}", (x, y), xytext=(8, -12), textcoords="offset points",
                        color=TEXT_2, fontsize=8.5)
    bx, by = best["cost_per_resolved"] * 1000, best["resolution_rate"] * 100
    ax.scatter([bx], [by], s=230, facecolors="none", edgecolors=TEXT, linewidths=1.5, zorder=5)
    saving = 1 - best["cost_per_resolved"] / base["cost_per_resolved"]
    ax.annotate(f"Ngưỡng chọn 0.6\n{by:.1f}% · ${bx:.2f}/1k ticket\nrẻ hơn baseline {saving:.0%}",
                (bx, by), xytext=(40, -62), textcoords="offset points", color=TEXT, fontsize=9,
                arrowprops={"arrowstyle": "-", "color": TEXT_2, "lw": 1})
    ax.annotate(f"100% Sonnet\n{base['resolution_rate']*100:.1f}% · ${base['cost_per_resolved']*1000:.2f}/1k ticket",
                (base["cost_per_resolved"] * 1000, base["resolution_rate"] * 100), xytext=(-150, -38),
                textcoords="offset points", color=TEXT, fontsize=9,
                arrowprops={"arrowstyle": "-", "color": TEXT_2, "lw": 1})

    ax.set_xlim(0, 9.3)
    ax.set_ylim(80, 100)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:.0f}"))
    ax.yaxis.set_major_locator(MultipleLocator(2))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_xlabel("Cost per 1,000 resolved tickets (USD)", color=TEXT_2)
    ax.set_ylabel("Resolution rate", color=TEXT_2)
    ax.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT_2, length=0)
    ax.set_title("Router Pareto: cost per resolved ticket vs resolution rate\n"
                 "1,000 ticket eval giả lập, quét ngưỡng confidence 0.0–1.0, human cost = $0",
                 loc="left", color=TEXT, fontsize=11.5)
    leg = ax.legend(loc="lower right", frameon=False, labelcolor=TEXT)
    for h in leg.legend_handles:
        h.set_sizes([50])

    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    print(f"Đã ghi {out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
