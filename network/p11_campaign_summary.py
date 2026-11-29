#!/usr/bin/env python3
"""Summarize a P1-1 netem campaign directory (P1_1_NETEM_PROTOCOL.md): per condition, pass
rates, G1 per-repetition-median statistics (median, p95, max, bootstrap 95% CI: 2000 resamples,
seed 20260810), pooled per-event G1 p95/max, G6 detection and reconvergence statistics, and the
pre-specified predictions P1-P4.

Usage: python3 p11_campaign_summary.py <campaign_dir>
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
    R = [json.loads(p.read_text()) for p in sorted(d.glob("p11_campaign_rep*_result.json"))]
    conds = sorted({(r["delay_ms"], r["loss_pct"]) for r in R})
    out = {"campaign_dir": d.name, "repetitions": len(R), "conditions": {}}
    preds = {"P1": True, "P2": True, "P3": True, "P4": True}
    for dm, lp in conds:
        rs = [r for r in R if r["delay_ms"] == dm and r["loss_pct"] == lp]
        g1 = [r.get("G1") or {} for r in rs]
        g6 = [r.get("G6") or {} for r in rs]
        rep_med = [(x.get("latency_summary_ms") or {}).get("median") for x in g1]
        rep_med = [x for x in rep_med if x is not None]
        pooled = [s["propagation_latency_ms"] for x in g1 for s in x.get("samples", [])]
        det = [x["detection_time_s"] for x in g6 if x.get("detection_time_s") is not None]
        rec = [x["reconvergence_time_s"] for x in g6 if x.get("reconvergence_time_s") is not None]
        c = {
            "n": len(rs),
            "g1_pass": sum(bool(x.get("pass")) for x in g1),
            "g6_pass": sum(bool(x.get("pass")) for x in g6),
            "fatal_errors": [r.get("rep") for r in rs if r.get("fatal_error")],
            "g1_rep_median_ms": summ(rep_med),
            "g1_pooled_events": None if not pooled else dict(n=len(pooled), median=st.median(pooled),
                                                              p95=q(pooled, .95), maximum=max(pooled)),
            "g1_events_per_rep": summ([x.get("n_apply_events_observed", 0) for x in g1]),
            "g6_detection_s": summ(det),
            "g6_reconvergence_s": summ(rec),
        }
        c["P1"] = c["n"] == 30 and c["g1_pass"] == 30 and c["g6_pass"] == 30
        c["P2_median_minus_d_ms"] = (st.median(rep_med) - dm) if rep_med else None
        c["P2"] = rep_med != [] and 0.0 <= c["P2_median_minus_d_ms"] <= 1.0
        c["P3"] = bool(det) and 3.0 <= st.median(det) <= 3.6
        c["P4"] = bool(rec) and st.median(rec) <= 2.0
        for k in preds:
            preds[k] = preds[k] and c[k]
        out["conditions"][f"d{dm}_l{lp}"] = c
    out["predictions_all_conditions"] = preds
    text = json.dumps(out, indent=1)
    (d / "p11_campaign_summary.json").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
