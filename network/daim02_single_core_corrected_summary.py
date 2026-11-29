"""Summarize the corrected single-Core baseline for DAIM-02 (process_per_rule reported; other modes retained).

Usage: python3 daim02_single_core_corrected_summary.py  (reads the newest verify_*/official_* run)
"""
import json, random, statistics as st, sys, glob, os
from pathlib import Path
A = str(Path(__file__).resolve().parent.parent / "results/network/single_core_corrected")
off = sorted(glob.glob(A + "/official_*"))[-1]
ver = sorted(glob.glob(A + "/verify_*"))[-1]
V = [json.loads(l) for l in open(ver + "/attempts.jsonl")]
L = [json.loads(l) for l in open(off + "/attempts.jsonl")]

def q(v, p):
    v = sorted(v); k = (len(v) - 1) * p; f = int(k); c = min(f + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)

def boot(v, seed=20260810, n=2000):
    r = random.Random(seed); m = sorted(st.median([r.choice(v) for _ in v]) for _ in range(n))
    return [q(m, 0.025), q(m, 0.975)]

def summ(v):
    return dict(n=len(v), median=st.median(v), p95=q(v, .95), maximum=max(v), median_bootstrap_95_ci=boot(v))

out = dict(verify_dir=os.path.basename(ver), official_dir=os.path.basename(off),
           verify_pass=sum(bool(r.get("verification_pass")) for r in V), verify_n=len(V))
for mode in ("process_per_rule", "persistent", "reactive_osken"):
    rs = [r for r in L if r["mode"] == mode]
    el = [r for r in rs if r.get("eligible_timing")]
    d = dict(trials=len(rs), eligible=len(el), dispatch_to_confirmed_ms=summ([r["latency_ns"] / 1e6 for r in el]))
    if mode != "reactive_osken":
        t = lambda r: r["timing"]["timestamps"]
        d["core_decision_ms"] = summ([(t(r)["c_decision_done_ns"] - t(r)["c_entry_ns"]) / 1e6 for r in el])
    out[mode] = d
print(json.dumps(out, indent=1))
open(off + "/daim02_single_core_summary.json", "w").write(json.dumps(out, indent=1))
