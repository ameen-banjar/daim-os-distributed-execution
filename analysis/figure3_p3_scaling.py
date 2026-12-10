"""Regenerate the manuscript's Figure 3 (version 1.5.0): full-mesh startup and populated-state
convergence versus cluster size.

Series (median over 30 bring-ups per point, whiskers = percentile bootstrap 95% CI on the median,
2000 resamples, same functions as figure3_g7_scaling.py):
  - G7 full-mesh startup, transport version 1.4.0 (Table 7 of the manuscript), seed 20260809;
  - G7P full-mesh startup at L = 0, and populated-state convergence at L = 512 and L = 3968
    (Table 8), seed 20261209 (P3 pre-run note D-P3-1).
The y-axis is logarithmic because the values span 7 ms to 1.5 s.

Usage: python3 analysis/figure3_p3_scaling.py <g7_summary.json> <p3_campaign_dir> <out_stem>
Writes out_stem.png, out_stem.pdf and out_stem_table.csv.
"""
import csv
import glob
import json
import os
import statistics
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from figure3_g7_scaling import bootstrap_ci  # noqa: E402

NS = (2, 4, 8, 16, 32)
INK = "#1f1f1f"
INK2 = "#5c5c5c"
GRID = "#e3e3e3"


def series_g7(src):
    by_n = {}
    for r in json.load(open(src)):
        if r.get("pass") and r.get("convergence_s") is not None:
            by_n.setdefault(r["n_nodes"], []).append(r["convergence_s"] * 1000.0)
    return {n: (statistics.median(v), *bootstrap_ci(v)) for n, v in by_n.items()}


def series_g7p(root, load, field):
    out = {}
    for n in NS:
        rs = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(
            root, "E2", f"g7p_n{n:02d}_l{load:04d}_campaign_rep*_result.json")))]
        if field == "convergence_s":
            rs = [r for r in rs if r["pass"] and r["all_complete_matching"] and r["final_all_match"]]
        v = [r[field] * 1000.0 for r in rs]
        out[n] = (statistics.median(v), *bootstrap_ci(v, seed=20261209))
    return out


def main(g7_src, root, stem):
    series = [
        ("G7 startup, v1.4.0 (Table 7)", series_g7(g7_src), "#8a8a8a", "s", "--"),
        ("G7P startup, L = 0", series_g7p(root, 0, "mesh_startup_s"), "#257de0", "o", "-"),
        ("Convergence, L = 512", series_g7p(root, 512, "convergence_s"), "#f47230", "^", "-"),
        ("Convergence, L = 3968", series_g7p(root, 3968, "convergence_s"), "#00b894", "D", "-"),
    ]
    with open(stem + "_table.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["series", "n_nodes", "median_ms", "ci_low_ms", "ci_high_ms"])
        for name, data, *_ in series:
            for n in NS:
                w.writerow([name, n, *(round(x, 3) for x in data[n])])

    fig, ax = plt.subplots(figsize=(9.6, 6.2))
    xs = list(range(len(NS)))
    for name, data, color, marker, ls in series:
        med = [data[n][0] for n in NS]
        err = [[data[n][0] - data[n][1] for n in NS], [data[n][2] - data[n][0] for n in NS]]
        ax.plot(xs, med, color=color, linewidth=2, linestyle=ls, marker=marker, markersize=8,
                markeredgecolor="white", markeredgewidth=1.5, label=name, zorder=3)
        ax.errorbar(xs, med, yerr=err, fmt="none", ecolor=color, capsize=5, linewidth=1.2, zorder=2)
    # Direct labels at the right end, in text ink (identity is carried by the marker beside them).
    ends = {"G7 startup, v1.4.0 (Table 7)": (0, -14), "G7P startup, L = 0": (0, 6),
            "Convergence, L = 512": (0, 0), "Convergence, L = 3968": (0, 0)}
    for name, data, color, marker, ls in series:
        dx, dy = ends[name]
        ax.annotate("%.1f ms" % data[32][0] if data[32][0] < 1000 else "%.2f s" % (data[32][0] / 1000),
                    (xs[-1], data[32][0]), textcoords="offset points", xytext=(12 + dx, dy),
                    va="center", color=INK, fontsize=13)
    ax.set_yscale("log")
    ax.set_ylim(4, 3000)
    ax.set_yticks([5, 10, 20, 50, 100, 200, 500, 1000, 2000])
    ax.set_yticklabels(["5", "10", "20", "50", "100", "200", "500", "1000", "2000"])
    ax.set_xticks(xs)
    ax.set_xticklabels([str(n) for n in NS], fontsize=15)
    ax.tick_params(axis="y", labelsize=14, colors=INK2)
    ax.tick_params(axis="x", colors=INK2)
    ax.set_xlim(-0.3, len(NS) - 0.2)
    ax.set_xlabel("Number of nodes (N); doubling sequence, not a linear scale", fontsize=15, color=INK)
    ax.set_ylabel("Time from barrier release (ms, log scale)", fontsize=15, color=INK)
    ax.set_title("Full-mesh startup and populated-state convergence versus cluster size,\n"
                 "30 bring-ups per point, whiskers = bootstrap 95% CI on the median",
                 fontsize=15, loc="left", color=INK)
    ax.grid(axis="y", which="major", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#9a9a9a")
    leg = ax.legend(loc="upper left", fontsize=12.5, frameon=False)
    for t in leg.get_texts():
        t.set_color(INK)
    fig.tight_layout()
    fig.savefig(stem + ".png", dpi=200)
    fig.savefig(stem + ".pdf")
    for name, data, *_ in series:
        print(name, " ".join("N=%d %.1f [%.1f, %.1f]" % (n, *data[n]) for n in NS))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
