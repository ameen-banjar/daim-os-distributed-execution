#!/usr/bin/env python3
"""P3 E1 (ablation) summary against the frozen predictions.

Reads one P3 campaign directory and prints, per variant, the primary outcome counts, the
secondary outcomes, and whether the frozen prediction holds (threshold 27/30, or 30/30 where the
protocol says so). A4 conflict counts are taken from the raw events (`apply` with result
`ownership_conflict`); for A0 the contested G8 MAC is excluded so that only spurious conflicts count.

Usage: python3 analysis/p3_e1_ablation.py results/network/distributed/p3/campaign_<TS>
"""
import collections
import glob
import gzip
import json
import os
import sys

G8_MAC = "02:00:00:00:99:99"


def gate_results(unit_dir):
    files = glob.glob(os.path.join(unit_dir, "gate_results_*.json"))
    if len(files) != 1:
        raise SystemExit(f"{unit_dir}: expected one gate_results file, found {len(files)}")
    return json.load(open(files[0]))


def raw_counts(unit_dir, exclude_mac=None):
    files = glob.glob(os.path.join(unit_dir, "raw_events_*.jsonl.gz"))
    counts = collections.Counter()
    with gzip.open(files[0], "rt") as fh:
        for line in fh:
            e = json.loads(line)
            if e.get("event") == "apply" and e.get("mac") != exclude_mac:
                counts[e.get("result")] += 1
    return counts


def units(root, name):
    dirs = sorted(d for d in glob.glob(os.path.join(root, "E1", f"{name}_rep[0-9][0-9]"))
                  if os.path.isdir(d))
    return dirs


def verdict(k, n, need):
    return f"{k}/{n} -> {'HOLDS' if k >= need else 'FAILS'} (needs >= {need})"


def main():
    root = sys.argv[1]
    out = {}

    # A0 control.
    a0 = [gate_results(d) for d in units(root, "A0")]
    a0_g6k = sum(r["G6"]["G6K"]["held_with_origin_identity"] for r in a0)
    a0_pass = {g: sum(r[g]["pass"] for r in a0) for g in ("G1", "G6", "G8")}
    a0_agree = sum(r["G8"]["G8L"]["owner_agreement"] for r in a0)
    a0_later = sum(r["G8"]["G8L"]["winner_is_later_learner"] for r in a0)
    a0_owner_patterns = collections.Counter(
        tuple(r["G8"]["G8L"]["owners"][str(i)] for i in range(1, 5)) for r in a0)
    a0_spurious = [raw_counts(d, exclude_mac=G8_MAC)["ownership_conflict"] for d in units(root, "A0")]
    print(f"A0 (n={len(a0)}): G6K key held with origin identity {verdict(a0_g6k, len(a0), 30)}")
    print(f"   gate passes {a0_pass}; G8L owner agreement {a0_agree}/{len(a0)}, "
          f"winner = later learner {a0_later}/{len(a0)}; owner patterns (n1..n4) {dict(a0_owner_patterns)}")
    print(f"   conflicts on MACs other than the G8 MAC, per rep: max {max(a0_spurious)}, "
          f"reps with any {sum(c > 0 for c in a0_spurious)}")
    out["A0"] = dict(n=len(a0), g6k_held=a0_g6k, gate_pass=a0_pass, g8l_agreement=a0_agree,
                     g8l_winner_later=a0_later,
                     g8l_owner_patterns={"-".join(map(str, k)): v for k, v in a0_owner_patterns.items()},
                     spurious_conflict_reps=sum(c > 0 for c in a0_spurious))

    # A1 no_snapshot.
    a1 = [gate_results(d) for d in units(root, "A1")]
    a1_absent = sum(not r["G6"]["G6K"]["held_with_origin_identity"] and r["G6"]["G6K"]["dump_received"]
                    and r["G6"]["G6K"]["origin_learned"] for r in a1)
    a1_dump_missing = sum(not r["G6"]["G6K"]["dump_received"] for r in a1)
    a1_g6 = sum(r["G6"]["pass"] for r in a1)
    g9 = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(root, "E1", "g9_A1_G9_rep*_result.json")))]
    g9_c2_fail = sum(not r["C2"]["ok"] for r in g9)
    g9_c3_fail = sum(not r["C3"]["ok"] for r in g9)
    g9_missing = sorted(len(r["C2"]["missing_a_at_node4"]) for r in g9)
    g9_pass = sum(r["pass"] for r in g9)
    print(f"A1 (n={len(a1)}): G6K key absent at node 4 at deadline {verdict(a1_absent, len(a1), 27)}"
          f" (dumps missing {a1_dump_missing})")
    print(f"   G6 pass {a1_g6}/{len(a1)}; G9 (n={len(g9)}) pass {g9_pass}, C2 failed {g9_c2_fail}/{len(g9)}"
          f" (predicted 30/30 -> {'HOLDS' if g9_c2_fail == len(g9) == 30 else 'FAILS'}); C3 failed {g9_c3_fail};"
          f" A keys missing at node 4: min {g9_missing[0]}, max {g9_missing[-1]}")
    out["A1"] = dict(n=len(a1), g6k_absent=a1_absent, g6_pass=a1_g6, g9_n=len(g9), g9_c2_failed=g9_c2_fail,
                     g9_pass=g9_pass, g9_c3_failed=g9_c3_fail,
                     g9_missing_a_min=g9_missing[0], g9_missing_a_max=g9_missing[-1])

    # A2 no_version_check.
    expected = {"G2": ["new", "duplicate"], "G3": ["new", "stale_rejected"],
                "G4": ["new", "stale_rejected", "updated"]}
    a2 = [gate_results(d) for d in units(root, "A2")]
    out["A2"] = {"n": len(a2)}
    for g, exp in expected.items():
        differ = sum(r[g]["observed_results"] != exp for r in a2)
        seqs = collections.Counter(tuple(r[g]["observed_results"]) for r in a2)
        print(f"A2 {g}: sequence differs from {exp} {verdict(differ, len(a2), 30)}; observed {dict(seqs)}")
        out["A2"][g] = dict(differ=differ, observed={",".join(k): v for k, v in seqs.items()})

    # A3 lww_conflict.
    a3 = [gate_results(d) for d in units(root, "A3")]
    a3_agree = sum(r["G8"]["G8L"]["owner_agreement"] for r in a3)
    a3_later = sum(r["G8"]["G8L"]["winner_is_later_learner"] for r in a3)
    a3_dumps = sum(r["G8"]["G8L"]["dumps_ok"] for r in a3)
    print(f"A3 (n={len(a3)}): owner agreement {verdict(a3_agree, len(a3), 27)}; "
          f"winner = later learner {verdict(a3_later, len(a3), 27)}; dumps ok {a3_dumps}")
    out["A3"] = dict(n=len(a3), agreement=a3_agree, winner_later=a3_later, dumps_ok=a3_dumps)

    # A4 no_host_port_filter.
    a4_dirs = units(root, "A4")
    a4_conf = [raw_counts(d)["ownership_conflict"] for d in a4_dirs]
    a4_g1 = sum(gate_results(d)["G1"]["pass"] for d in a4_dirs)
    a4_any = sum(c > 0 for c in a4_conf)
    srt = sorted(a4_conf)
    print(f"A4 (n={len(a4_dirs)}): reps with >= 1 spurious conflict {verdict(a4_any, len(a4_dirs), 30)}; "
          f"conflicts per rep median {srt[len(srt) // 2]}, min {srt[0]}, max {srt[-1]}; G1 pass {a4_g1}/{len(a4_dirs)}")
    out["A4"] = dict(n=len(a4_dirs), reps_with_conflict=a4_any, conflicts_min=srt[0], conflicts_max=srt[-1],
                     g1_pass=a4_g1)

    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
