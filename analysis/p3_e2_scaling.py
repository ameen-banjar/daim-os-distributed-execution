#!/usr/bin/env python3
"""P3 E2 (populated-state scaling, G7P) summary against the frozen predictions P1-P3.

Per cell (N, L): bring-ups, bring-ups in which every node completed with a matching digest
within 30 s, populated-state convergence time (barrier release -> last node's table_complete with
a matching digest; L > 0 only), mesh-startup time (all cells), snapshot entries and bytes sent,
overflows and disconnects. Statistics: median, p95, max, bootstrap 95% CI on the median (2000
resamples, seed 20261209). Writes a CSV for Table 6 / Figure 3 next to the campaign when --csv is
given.

Usage: python3 analysis/p3_e2_scaling.py results/network/distributed/p3/campaign_<TS> [--csv out.csv]
"""
import csv
import glob
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from figure3_g7_scaling import bootstrap_ci, percentile  # noqa: E402

SEED = 20261209
NS = (2, 4, 8, 16, 32)
LS = (0, 512, 3968)


def describe(xs):
    """Median, p95, max and bootstrap 95% CI on the median, with the same percentile and bootstrap
    functions as figure3_g7_scaling.py (the manuscript's convention), seed 20261209."""
    xs = [x for x in xs if x is not None]  # file (repetition) order, as figure3_g7_scaling.py
    if not xs:
        return None
    lo, hi = bootstrap_ci(xs, seed=SEED)
    return dict(n=len(xs), median=statistics.median(xs), p95=percentile(xs, 0.95), max=max(xs), ci95=[lo, hi])


def main():
    root = sys.argv[1]
    csv_path = sys.argv[sys.argv.index("--csv") + 1] if "--csv" in sys.argv else None
    cells = {}
    p1_fail = []
    p3_fail = []
    for n in NS:
        for load in LS:
            files = sorted(glob.glob(os.path.join(root, "E2", f"g7p_n{n:02d}_l{load:04d}_campaign_rep*_result.json")))
            rs = [json.load(open(f)) for f in files]
            ok = [r for r in rs if r["pass"] and r["all_complete_matching"] and r["final_all_match"]
                  and r["content_unchanged_after_complete"]]
            conv = [r["convergence_s"] for r in ok] if load else []
            mesh = [r["mesh_startup_s"] for r in rs]
            ovf = sum(r["overflow_forced_reconnects_total"] for r in rs)
            disc = sum(r["disconnects_total"] for r in rs)
            entries = statistics.median(r["snapshot_entries_sent_total"] for r in rs)
            mbytes = statistics.median(r["bytes_sent_total"] for r in rs) / 1e6
            preload_bad = sum(not r["preload_ok"] for r in rs)
            conv_lt_mesh = sum(r["convergence_s"] < r["mesh_startup_s"] for r in ok) if load else None
            if load and len(ok) != len(rs):
                p1_fail.append((n, load, len(rs) - len(ok)))
            if ovf or disc:
                p3_fail.append((n, load, ovf, disc))
            cells[(n, load)] = dict(reps=len(rs), complete=len(ok), conv=describe(conv), mesh=describe(mesh),
                                    entries=entries, mbytes=mbytes, overflows=ovf, disconnects=disc,
                                    preload_bad=preload_bad, conv_before_mesh=conv_lt_mesh,
                                    k=rs[0]["k_per_node"], total=rs[0]["reference_total"])
            c = cells[(n, load)]
            conv_s = (f"conv median {c['conv']['median']:.3f} s CI [{c['conv']['ci95'][0]:.3f}, {c['conv']['ci95'][1]:.3f}] "
                      f"p95 {c['conv']['p95']:.3f} max {c['conv']['max']:.3f}") if c["conv"] else "conv n/a (L = 0)"
            print(f"N={n:2d} L={load:4d} (K={c['k']}, total {c['total']}): reps {c['reps']}, complete {c['complete']}; "
                  f"{conv_s}; mesh median {c['mesh']['median']:.3f} s p95 {c['mesh']['p95']:.3f} max {c['mesh']['max']:.3f}; "
                  f"entries {entries:.0f}, {mbytes:.2f} MB; ovf {ovf}, disc {disc}, preload bad {preload_bad}"
                  + (f"; conv < own mesh in {conv_lt_mesh}" if load else ""))

    n_pop = sum(cells[(n, l)]["reps"] for n in NS for l in LS if l)
    print(f"\nP1 (all {n_pop} populated bring-ups complete with matching digest within 30 s): "
          f"{'HOLDS' if not p1_fail and n_pop == 300 else 'FAILS ' + str(p1_fail)}")
    p2 = []
    for n in NS:
        m0 = cells[(n, 0)]["mesh"]["median"]
        m512 = cells[(n, 512)]["conv"]["median"]
        m3968 = cells[(n, 3968)]["conv"]["median"]
        a, b, c = m3968 > m512, m512 > m0, m3968 > m0
        p2.append((n, a and b and c))
        print(f"P2 N={n:2d}: L0 mesh {m0:.3f}, L512 conv {m512:.3f}, L3968 conv {m3968:.3f} -> "
              f"3968>512 {a}, 512>L0 {b}, 3968>L0 {c} -> {'HOLDS' if a and b and c else 'FAILS'}")
    print(f"P2 overall: {'HOLDS' if all(ok for _, ok in p2) else 'FAILS at N=' + str([n for n, ok in p2 if not ok])}")
    print(f"P3 (no overflow, no disconnect): {'HOLDS' if not p3_fail else 'FAILS ' + str(p3_fail)}")

    if csv_path:
        with open(csv_path, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["N", "L", "K", "total", "reps", "complete", "conv_median_s", "conv_ci_lo", "conv_ci_hi",
                        "conv_p95_s", "conv_max_s", "mesh_median_s", "mesh_ci_lo", "mesh_ci_hi", "mesh_p95_s",
                        "mesh_max_s", "snapshot_entries_median", "bytes_sent_median_MB", "overflows", "disconnects"])
            for (n, load), c in sorted(cells.items()):
                cv = c["conv"] or {}
                m = c["mesh"]
                w.writerow([n, load, c["k"], c["total"], c["reps"], c["complete"],
                            *(round(x, 4) if x is not None else "" for x in
                              (cv.get("median"), (cv.get("ci95") or [None, None])[0], (cv.get("ci95") or [None, None])[1],
                               cv.get("p95"), cv.get("max"))),
                            round(m["median"], 4), round(m["ci95"][0], 4), round(m["ci95"][1], 4), round(m["p95"], 4),
                            round(m["max"], 4), round(c["entries"]), round(c["mbytes"], 3), c["overflows"],
                            c["disconnects"]])
        print(f"wrote {csv_path}")


if __name__ == "__main__":
    main()
