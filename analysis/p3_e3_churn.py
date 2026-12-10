#!/usr/bin/env python3
"""P3 E3 (broadened churn, G9X) summary against the frozen predictions.

Per condition: C1-C4 counts over all origins, catch-up per partition, final-state time, detection
time, skipped intermediate B updates, generator loss, deferred-queue overflows (from the deadline
table dumps' transport_stats) and disconnects by reason code. Statistics: median, p95, max and a
bootstrap 95% CI on the median (2000 resamples, seed 20261209, frozen pre-run notes D-P3-1).

Usage: python3 analysis/p3_e3_churn.py results/network/distributed/p3/campaign_<TS>
"""
import collections
import glob
import gzip
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from figure3_g7_scaling import bootstrap_ci, percentile  # noqa: E402

SEED = 20261209
STRICT = {"X1", "X2", "X3", "X4"}


def describe(xs):
    """Median, p95, max and bootstrap 95% CI on the median, with the same percentile and bootstrap
    functions as figure3_g7_scaling.py (the manuscript's convention), seed 20261209."""
    xs = [x for x in xs if x is not None]  # file (repetition) order, as figure3_g7_scaling.py
    if not xs:
        return None
    lo, hi = bootstrap_ci(xs, seed=SEED)
    return dict(n=len(xs), median=statistics.median(xs), p95=percentile(xs, 0.95), max=max(xs), ci95=[lo, hi])


def overflow_count(raw_path):
    last = {}
    with gzip.open(raw_path, "rt") as fh:
        for line in fh:
            if '"table_dump"' not in line:
                continue
            e = json.loads(line)
            if e.get("event") == "table_dump" and e.get("transport_stats"):
                last[e["source"]] = e["transport_stats"]["deferred_updates_overflow_forced_reconnects"]
    return sum(last.values()), len(last)


def main():
    root = sys.argv[1]
    out = {}
    for cond in ("X1", "X2", "X3", "X4", "X5"):
        files = sorted(glob.glob(os.path.join(root, "E3", f"g9x_{cond}_campaign_rep*_result.json")))
        rs = [json.load(open(f)) for f in files]
        n = len(rs)
        crit = {c: sum(all(o[c]["ok"] if c != "C1" else all(v["ok"] for v in o["C1"].values())
                            for o in r["per_origin"].values()) for r in rs) for c in ("C1", "C2", "C3", "C4")}
        passed = sum(r["pass"] for r in rs)
        nparts = len(rs[0]["cond_spec"]["partitions"])
        catch = [[r["partitions"][i]["catch_up_s"] for r in rs] for i in range(nparts)]
        detect = [[r["partitions"][i]["detection_s"] for r in rs] for i in range(nparts)]
        between = (sum(bool(r["partitions"][0]["caught_up_before_next_block"]) for r in rs) if nparts > 1 else None)
        final = [r["final_state_s"] for r in rs]
        loss = sum(o["generator_loss"] for r in rs for o in r["per_origin"].values())
        skipped = [o["skipped_intermediate_b_at_node4"] for r in rs for o in r["per_origin"].values()]
        self_inv = [o["C4"].get("self_origin_invalid_at_origin", 0) for r in rs for o in r["per_origin"].values()]
        reasons = collections.Counter()
        for r in rs:
            for node, cnt in r["disconnect_reasons_by_node"].items():
                for code, k in cnt.items():
                    reasons[code] += k
        ovf = [overflow_count(f.replace("_result.json", "_raw_events.jsonl.gz")) for f in files]
        dumps_bad = sum(not all(r["dumps_ok"].values()) for r in rs)
        if cond in STRICT:
            verdict = {c: ("HOLDS" if crit[c] == n == 30 else "FAILS") for c in crit}
        else:
            verdict = {c: ("HOLDS" if crit[c] >= 27 and n == 30 else "FAILS") for c in ("C2", "C3")}
            verdict.update({"C1": "reported", "C4": "reported"})
        print(f"{cond} (n={n}): pass {passed}/{n}; " +
              "; ".join(f"{c} {crit[c]}/{n} [{verdict[c]}]" for c in ("C1", "C2", "C3", "C4")))
        for i in range(nparts):
            print(f"   partition {i + 1}: catch-up {describe(catch[i])}; detection {describe(detect[i])}; "
                  f"catch-up missing {sum(x is None for x in catch[i])}")
        if between is not None:
            print(f"   caught up between partitions {between}/{n}")
        print(f"   final-state {describe(final)} (missing {sum(x is None for x in final)})")
        print(f"   generator loss {loss}; skipped B at node 4 per origin median {statistics.median(skipped)} "
              f"(range {min(skipped)}-{max(skipped)}); self-origin invalid at origin median {statistics.median(self_inv)}")
        print(f"   overflow-forced reconnects total {sum(o for o, _ in ovf)} (reps with any {sum(o > 0 for o, _ in ovf)}, "
              f"dump stats from {min(k for _, k in ovf)}-{max(k for _, k in ovf)} nodes); disconnect reasons {dict(reasons)}; "
              f"dump failures {dumps_bad}")
        out[cond] = dict(n=n, passed=passed, criteria=crit, verdict=verdict,
                         catch_up=[describe(c) for c in catch], detection=[describe(d) for d in detect],
                         caught_up_between=between, final_state=describe(final), generator_loss=loss,
                         skipped_b_median=statistics.median(skipped), skipped_b_range=[min(skipped), max(skipped)],
                         overflow_reconnects=sum(o for o, _ in ovf), disconnect_reasons=dict(reasons))
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
