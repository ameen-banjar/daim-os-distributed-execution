"""Regenerate the manuscript's Figure 3 (G7 convergence time versus cluster size).

Input: a scaling_summary_g7_*.json file (one row per repetition and N).
Statistics: per-N median of convergence_s over repetitions, with a percentile bootstrap 95% CI on
the median (2000 resamples, seed 20260809, the G7 gate's own seed), as in the manuscript's Table 6.

Usage: python3 analysis/figure3_g7_scaling.py results/network/distributed/scaling_summary_g7_20260813T051346Z.json out_stem
Writes out_stem.png, out_stem.pdf and out_stem_table.csv.
"""
import csv
import json
import random
import statistics
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def percentile(values, q):
    """Linear-interpolation percentile, identical to distributed_prototype_gate.py."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def bootstrap_ci(values, seed=20260809, reps=2000):
    """Percentile bootstrap of the median, identical to distributed_prototype_gate.py."""
    rng = random.Random(seed)
    medians = []
    for _ in range(reps):
        sample = [values[rng.randrange(len(values))] for _ in values]
        medians.append(statistics.median(sample))
    return percentile(medians, 0.025), percentile(medians, 0.975)


def main(src, stem):
    rows = json.load(open(src))
    by_n = {}
    for r in rows:
        if r.get("pass") and r.get("convergence_s") is not None:
            by_n.setdefault(r["n_nodes"], []).append(r["convergence_s"] * 1000.0)
    ns = sorted(by_n)
    table = []
    for n in ns:
        v = by_n[n]
        lo, hi = bootstrap_ci(v)
        p95 = percentile(v, 0.95)
        table.append((n, len(v), statistics.median(v), p95, max(v), lo, hi))
    with open(stem + "_table.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["n_nodes", "repetitions", "median_ms", "p95_ms", "max_ms", "ci_low_ms", "ci_high_ms"])
        w.writerows(table)
    color = "#2b6cb0"
    fig, ax = plt.subplots(figsize=(9.6, 6.2))
    xs = list(range(len(ns)))
    meds = [row[2] for row in table]
    err = [[row[2] - row[5] for row in table], [row[6] - row[2] for row in table]]
    ax.plot(xs, meds, color=color, linewidth=3, marker="o", markersize=11, zorder=3)
    ax.errorbar(xs, meds, yerr=err, fmt="none", ecolor=color, capsize=7, linewidth=1.5, zorder=2)
    for i, (x, m) in enumerate(zip(xs, meds)):
        # A label above a point would cross the line when the next segment climbs steeply,
        # so such labels go to the upper left of the point instead.
        steep = i + 1 < len(meds) and meds[i + 1] - m > 30
        ax.annotate("%.1f ms" % m, (x, m), textcoords="offset points",
                    xytext=(-14, 18) if steep else (0, 26), ha="right" if steep else "center",
                    color=color, fontsize=15)
    ax.set_xticks(xs)
    ax.set_xticklabels([str(n) for n in ns], fontsize=16)
    ax.tick_params(axis="y", labelsize=16)
    ax.set_ylim(0, max(120, 1.15 * max(row[6] for row in table)))
    ax.set_xlim(-0.4, len(ns) - 0.6)
    ax.set_xlabel("Number of nodes (N) -- doubling sequence, not a linear scale", fontsize=16)
    ax.set_ylabel("Convergence time (ms)", fontsize=18)
    ax.set_title("Convergence time versus cluster size (ms), 30 repetitions per size,\n"
                 "whiskers = bootstrap 95% CI on the median", fontsize=18, loc="left")
    ax.grid(axis="y", color="#d9d9d9", linewidth=1.2)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.tight_layout()
    fig.savefig(stem + ".png", dpi=200)
    fig.savefig(stem + ".pdf")
    for t in table:
        print("N=%d n=%d median=%.1f p95=%.1f max=%.1f CI=[%.1f, %.1f] ms" % t)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
