#!/usr/bin/env python3
"""P3 E4 (durable epoch and safe restart, G10) summary against the frozen predictions.

Repetitions that fail the pre-check are reported and not counted (frozen protocol, E4).

Usage: python3 analysis/p3_e4_restart.py results/network/distributed/p3/campaign_<TS>
"""
import collections
import glob
import json
import os
import statistics
import sys

PREDICTED = {"R0": ("stale_rejected", "pre"), "R1": ("updated", "post")}


def main():
    root = sys.argv[1]
    out = {}
    for mode, (cls_pred, final_pred) in PREDICTED.items():
        rs = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(root, "E4", f"*{mode}*_result.json")))]
        counted = [r for r in rs if r.get("precheck_ok")]
        failed_pre = len(rs) - len(counted)
        cls_ok = sum(all(r["classification"].get(n) == cls_pred for n in ("1", "3")) for r in counted)
        fin_ok = sum(all(r["receivers_final_as_predicted"].values()) and len(r["receivers_final_as_predicted"]) == 3
                     for r in counted)
        origin_post = sum(bool(r.get("origin_final_is_post")) for r in counted)
        transient = sum(bool(r.get("node4_transient_post")) for r in counted)
        pred = sum(bool(r.get("prediction_met")) for r in counted)
        cls_seen = collections.Counter(tuple(r["classification"].get(n) for n in ("1", "3")) for r in counted)
        pre_seq = collections.Counter(r["pre_identity"][2] for r in counted)
        ready = [r["restart_ready_after_kill_s"] for r in counted if r.get("restart_ready_after_kill_s") is not None]
        dumps_bad = sum(not all(v["dump_ok"] for v in r["final"].values()) for r in counted)
        n = len(counted)
        print(f"{mode}: n={len(rs)}, pre-check failed {failed_pre}, counted {n}")
        print(f"   receivers 1,3 classify '{cls_pred}': {cls_ok}/{n} -> {'HOLDS' if cls_ok == n == 30 else 'FAILS'}; seen {dict(cls_seen)}")
        print(f"   final record at 1,3,4 is {final_pred}-restart: {fin_ok}/{n} -> {'HOLDS' if fin_ok == n == 30 else 'FAILS'}")
        print(f"   origin (node 2) final is post-restart {origin_post}/{n}; node 4 transiently held post {transient}/{n}; "
              f"prediction_met {pred}/{n}; dump failures {dumps_bad}")
        print(f"   pre-restart sequence of X {dict(pre_seq)}; restart ready after kill median "
              f"{statistics.median(ready):.3f} s (min {min(ready):.3f}, max {max(ready):.3f})")
        out[mode] = dict(n=len(rs), precheck_failed=failed_pre, classification_ok=cls_ok, final_ok=fin_ok,
                         origin_post=origin_post, node4_transient_post=transient, prediction_met=pred,
                         dump_failures=dumps_bad, pre_sequence={str(k): v for k, v in pre_seq.items()},
                         restart_ready_median_s=round(statistics.median(ready), 3))
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
