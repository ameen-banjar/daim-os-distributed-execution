#!/usr/bin/env python3
"""P3 campaign driver (protocols/P3_STRENGTHENING_PROTOCOL.md): runs E0, E1, E4,
E3, E2 in that order, one repetition (one timed cluster) at a time, at low
priority, with a per-unit checkpoint so an interrupted campaign resumes where
it stopped.

  - E0 runs the v1.4.0 campaign scripts unchanged (campaign_distributed.py,
    30 repetitions of G1-G6 + G8, seed 20260810; run_g9_campaign.sh, 30
    repetitions of G9), with every v1.5.0 flag off.
  - E1, E4, E3, E2 run one unit per process. Units run in 30 blocks; a block
    holds each condition of the experiment once, in an order shuffled with
    the fixed seed (SEED below, recorded in P3_PRE_RUN_NOTES.md).
  - A unit is retried (at most MAX_INFRA_RETRIES times) only for an
    infrastructure fault before the gate starts: the cluster never came up.
    Every retried attempt is kept (renamed *_infra_attemptK) and counted. Any
    other outcome, timeouts and failed predictions included, is retained as
    is and never re-run.
  - Raw event logs are compressed after each unit (the manifest written by
    the unit holds the SHA-256 of the uncompressed file).

Usage (inside the VM):  sudo nohup nice -n 10 python3 p3_campaign.py --out <dir> &
"""
import argparse
import gzip
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 20261209
REPS = 30
MAX_INFRA_RETRIES = 2
UNIT_TIMEOUT_S = 1800
# Cluster bring-up failures only (start_cluster / build_cluster). G10's
# "restarted node 2 never became ready" happens inside the gate and is kept.
INFRA_PATTERNS = (re.compile(r"^node\d+ never became ready"), re.compile(r"failed to start after \d+ attempts"))

E1_UNITS = {
    "A0": ("distributed", "none", ["--gates", "G1,G6,G8", "--g6k", "--g8l"]),
    "A1": ("distributed", "no_snapshot", ["--gates", "G6", "--g6k"]),
    "A1_G9": ("g9", "no_snapshot", []),
    "A2": ("distributed", "no_version_check", ["--gates", "G2,G3,G4"]),
    "A3": ("distributed", "lww_conflict", ["--gates", "G8", "--g8l"]),
    "A4": ("distributed", "no_host_port_filter", ["--gates", "G1"]),
}
E4_UNITS = ("R0", "R1")
E3_UNITS = ("X1", "X2", "X3", "X4", "X5")
E2_UNITS = tuple((n, load) for n in (2, 4, 8, 16, 32) for load in (0, 512, 3968))


def log(out, msg):
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}"
    print(line, flush=True)
    with open(out / "progress.txt", "a") as h:
        h.write(line + "\n")


def blocks(units, tag):
    rng = random.Random(f"{SEED}-{tag}")
    order = []
    for rep in range(1, REPS + 1):
        block = list(units)
        rng.shuffle(block)
        order += [(rep, u) for u in block]
    return order


def run(cmd, env_extra, cwd=HERE, timeout=UNIT_TIMEOUT_S):
    env = dict(os.environ)
    env.pop("DAIM_ABLATION", None)
    env.pop("DAIM_P3_OBSERVE", None)
    env.update(env_extra)
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as exc:
        subprocess.run(["pkill", "-9", "-f", "daim_distributed_controller.py"], check=False)
        subprocess.run(["mn", "-c"], check=False, capture_output=True)
        return -9, (exc.stdout or b"").decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""), "UNIT_TIMEOUT"


def gzip_file(path):
    if path.exists():
        with path.open("rb") as src, gzip.open(str(path) + ".gz", "wb") as dst:
            shutil.copyfileobj(src, dst)
        path.unlink()


def is_infra_fault(result):
    fe = (result or {}).get("fatal_error") or {}
    msg = fe.get("message", "") or ""
    return bool(fe) and any(p.search(msg) for p in INFRA_PATTERNS)


def unit_files(d, stem):
    return [p for p in d.glob(f"{stem}*") if p.is_file()]


def run_unit(out, exp, d, stem, result_name, cmd, env_extra):
    """Runs one unit with the infrastructure-retry rule; returns its result
    dict (or None). Skips it if its result already exists (resume)."""
    res_path = d / result_name
    if res_path.exists():
        return json.loads(res_path.read_text())
    for attempt in range(0, MAX_INFRA_RETRIES + 1):
        t = time.monotonic()
        rc, so, se = run(cmd, env_extra)
        (d / f"{stem}_driver_stdout.txt").write_text(so[-20000:] + "\n--- stderr ---\n" + se[-20000:])
        result = json.loads(res_path.read_text()) if res_path.exists() else None
        log(out, f"{exp} {stem} attempt={attempt} rc={rc} {time.monotonic() - t:.0f}s")
        if result is not None and is_infra_fault(result) and attempt < MAX_INFRA_RETRIES:
            for p in unit_files(d, stem):
                p.rename(p.with_name(p.name.replace(stem, f"{stem}_infra_attempt{attempt}", 1)))
            with open(out / "infra_faults.jsonl", "a") as h:
                h.write(json.dumps({"exp": exp, "unit": stem, "attempt": attempt,
                                    "message": result["fatal_error"].get("message")}) + "\n")
            time.sleep(2)
            continue
        if result is None:
            res_path.write_text(json.dumps({"driver_error": {"rc": rc, "stderr": se[-4000:]}}, indent=2) + "\n")
        for p in d.glob(f"{stem}*raw_events*.jsonl"):
            gzip_file(p)
        return result
    return None


def e0(out):
    d = out / "E0"
    d.mkdir(exist_ok=True)
    done = d / "E0_DONE"
    if done.exists():
        return
    env = {"DAIM_CAMPAIGN_SEED": "20260810", "DAIM_CAMPAIGN_REPETITIONS": str(REPS)}
    if not (d / "g1_g8_DONE").exists():
        log(out, "E0 G1-G8 start (campaign_distributed.py, 30 repetitions)")
        rc, so, se = run([sys.executable, "campaign_distributed.py"], env, timeout=6 * 3600)
        (d / "g1_g8_stdout.txt").write_text(so + "\n--- stderr ---\n" + se)
        log(out, f"E0 G1-G8 exit {rc}")
        (d / "g1_g8_DONE").write_text(str(rc))
    if not (d / "g9_DONE").exists():
        log(out, "E0 G9 start (run_g9_campaign.sh, 30 repetitions)")
        rc, so, se = run(["bash", "run_g9_campaign.sh"], {}, timeout=6 * 3600)
        (d / "g9_stdout.txt").write_text(so + "\n--- stderr ---\n" + se)
        log(out, f"E0 G9 exit {rc}: {so.strip().splitlines()[-1] if so.strip() else ''}")
        (d / "g9_DONE").write_text(str(rc))
    done.write_text("done")


def e1(out):
    d = out / "E1"
    d.mkdir(exist_ok=True)
    for rep, u in blocks(E1_UNITS, "E1"):
        kind, ablation, args = E1_UNITS[u]
        env = {"DAIM_ABLATION": ablation}
        if kind != "g9":
            env["DAIM_P3_OBSERVE"] = "1"
        if kind == "g9":
            stem = f"g9_{u}_rep{rep:02d}"
            cmd = [sys.executable, "churn_gate_g9.py", "--out", str(d), "--label", u, "--rep", str(rep)]
            run_unit(out, "E1", d, stem, f"g9_{u}_rep{rep:02d}_result.json", cmd, env)
        else:
            rd = d / f"{u}_rep{rep:02d}"
            stem = f"{u}_rep{rep:02d}"
            marker = d / f"{stem}_result.json"
            if marker.exists():
                continue
            cmd = [sys.executable, "distributed_prototype_gate.py", *args, "--results-dir", str(rd)]
            for attempt in range(0, MAX_INFRA_RETRIES + 1):
                t = time.monotonic()
                rc, so, se = run(cmd, env)
                manifests = sorted(rd.glob("manifest_*.json")) if rd.exists() else []
                man = json.loads(manifests[-1].read_text()) if manifests else None
                log(out, f"E1 {stem} attempt={attempt} rc={rc} {time.monotonic() - t:.0f}s")
                if man and is_infra_fault(man) and attempt < MAX_INFRA_RETRIES:
                    rd.rename(rd.with_name(f"{stem}_infra_attempt{attempt}"))
                    with open(out / "infra_faults.jsonl", "a") as h:
                        h.write(json.dumps({"exp": "E1", "unit": stem, "attempt": attempt,
                                            "message": man["fatal_error"].get("message")}) + "\n")
                    time.sleep(2)
                    continue
                break
            (rd / "driver_stdout.txt").parent.mkdir(parents=True, exist_ok=True)
            (rd / "driver_stdout.txt").write_text(so[-20000:] + "\n--- stderr ---\n" + se[-20000:])
            for p in rd.glob("raw_events_*.jsonl"):
                gzip_file(p)
            marker.write_text(json.dumps({"unit": u, "rep": rep, "ablation": ablation, "rc": rc,
                                          "manifest": man}, indent=2) + "\n")


def e4(out):
    d = out / "E4"
    d.mkdir(exist_ok=True)
    for rep, m in blocks(E4_UNITS, "E4"):
        stem = f"g10_{m}_campaign_rep{rep:02d}"
        cmd = [sys.executable, "restart_gate_g10.py", "--mode", m, "--out", str(d), "--label", "campaign",
               "--rep", str(rep)]
        run_unit(out, "E4", d, stem, f"{stem}_result.json", cmd, {})


def e3(out):
    d = out / "E3"
    d.mkdir(exist_ok=True)
    for rep, c in blocks(E3_UNITS, "E3"):
        stem = f"g9x_{c}_campaign_rep{rep:02d}"
        cmd = [sys.executable, "churn_gate_g9x.py", "--cond", c, "--out", str(d), "--label", "campaign",
               "--rep", str(rep)]
        run_unit(out, "E3", d, stem, f"{stem}_result.json", cmd, {})


def e2(out):
    d = out / "E2"
    d.mkdir(exist_ok=True)
    for rep, (n, load) in blocks(E2_UNITS, "E2"):
        stem = f"g7p_n{n:02d}_l{load:04d}_campaign_rep{rep:02d}"
        cmd = [sys.executable, "populated_scaling_g7p.py", "--n", str(n), "--load", str(load), "--out", str(d),
               "--label", "campaign", "--rep", str(rep)]
        run_unit(out, "E2", d, stem, f"{stem}_result.json", cmd, {})


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="E0,E1,E4,E3,E2", help="subset, run in the frozen order")
    args = ap.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if not (out / "harness_sha256.txt").exists():
        files = sorted([*HERE.glob("*.py"), *HERE.glob("*.sh"), HERE.parent / "implementation/build/libdaim_distributed.so"])
        rc = subprocess.run(["sha256sum", *map(str, files)], capture_output=True, text=True)
        (out / "harness_sha256.txt").write_text(rc.stdout)
        (out / "uname.txt").write_text(subprocess.run(["uname", "-a"], capture_output=True, text=True).stdout)
        git = subprocess.run(["git", "-C", str(HERE.parent), "log", "-1", "--format=%H %ci"],
                             capture_output=True, text=True).stdout
        (out / "artifact_commit.txt").write_text(git)
    wanted = set(args.only.split(","))
    for name, fn in (("E0", e0), ("E1", e1), ("E4", e4), ("E3", e3), ("E2", e2)):
        if name in wanted:
            log(out, f"{name} start")
            fn(out)
            log(out, f"{name} done")
    log(out, "P3_CAMPAIGN_DONE")


if __name__ == "__main__":
    main()
