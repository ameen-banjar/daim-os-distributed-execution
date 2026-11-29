#!/usr/bin/env python3
"""Summarize a G9 campaign directory (G9_CHURN_PROTOCOL.md): pass counts (as
applied, with deviation D1, and as frozen), predictions P1-P4, and median /
p95 / max / bootstrap 95% CI (2000 resamples, seed 20260810) for catch-up time
and skipped intermediate B updates.

Usage: python3 g9_campaign_summary.py <campaign_dir>
"""
import json
import random
import statistics as st
import sys
from pathlib import Path


def q(v, p):
    v = sorted(v)
    k = (len(v) - 1) * p
    f = int(k)
    c = min(f + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def boot(v, seed=20260810, n=2000):
    r = random.Random(seed)
    m = sorted(st.median([r.choice(v) for _ in v]) for _ in range(n))
    return [q(m, 0.025), q(m, 0.975)]


def summ(v):
    return None if not v else dict(n=len(v), median=st.median(v), p95=q(v, .95), maximum=max(v),
                                   minimum=min(v), median_bootstrap_95_ci=boot(v))


def main():
    d = Path(sys.argv[1])
    R = [json.loads(p.read_text()) for p in sorted(d.glob("g9_campaign_rep*_result.json"))]
    catch = [r["catch_up_s"] for r in R if r.get("catch_up_s") is not None]
    skipped = [r["skipped_intermediate_b_at_node4"] for r in R if r.get("skipped_intermediate_b_at_node4") is not None]
    out = {
        "campaign_dir": d.name, "repetitions": len(R),
        "pass_applied_D1": sum(bool(r.get("pass")) for r in R),
        "pass_as_frozen": sum(bool(r.get("pass_as_frozen")) for r in R),
        "C1_ok": sum(all(c["ok"] for c in r["C1"].values()) for r in R if "C1" in r),
        "C2_ok": sum(r["C2"]["ok"] for r in R if "C2" in r),
        "C3_ok": sum(r["C3"]["ok"] for r in R if "C3" in r),
        "C4_ok_applied": sum(r["C4"]["ok"] for r in R if "C4" in r),
        "C4_ok_as_frozen": sum(r["C4"]["ok_as_frozen"] for r in R if "C4" in r),
        "self_origin_invalid_at_origin": summ([r["C4"]["self_origin_invalid_at_origin"] for r in R if "C4" in r]),
        "fatal_errors": [r["rep"] for r in R if r.get("fatal_error")],
        "generator_loss_zero": sum(r.get("generator_loss") == 0 for r in R),
        "catch_up_s": summ(catch),
        "skipped_intermediate_b_at_node4": summ(skipped),
        "node4_accepted_during_partition_max": max([r.get("node4_accepted_during_partition", 0) for r in R], default=None),
        "detection_s": summ([r["detection_s"] for r in R if r.get("detection_s") is not None]),
        "learned_b": summ([r["learned_b"] for r in R if "learned_b" in r]),
    }
    n = len(R)
    out["predictions"] = {
        "P1_30of30_pass_C1_C4_applied": out["pass_applied_D1"] == 30 and n == 30,
        "P1_as_frozen": out["pass_as_frozen"] == 30 and n == 30,
        "P2_generator_loss_zero_ge29": out["generator_loss_zero"] >= 29,
        "P3_catch_up_median_le_1.5_max_le_5": bool(catch) and len(catch) == n and st.median(catch) <= 1.5 and max(catch) <= 5,
        "P4_skipped_gt0_all": len(skipped) == n and all(x > 0 for x in skipped),
    }
    text = json.dumps(out, indent=1)
    (d / "g9_campaign_summary.json").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
