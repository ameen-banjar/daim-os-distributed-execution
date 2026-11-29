#!/usr/bin/env python3
"""P1-1: G1 and G6 under netem link delay/loss on the peer links (one repetition per process).

Implements the pre-specified, frozen protocol P1_1_NETEM_PROTOCOL.md (DAIM-02 manuscript
repository, frozen 2026-11-09 before this code was written).

One repetition: tc/netem on `lo`, matching only TCP packets with source or destination port in
16800-16807 (peer transport); fresh 4-node chain and cluster (distributed_prototype_gate.py
unchanged); G1 then G6 (gate functions unchanged); capture tc statistics; teardown; remove netem.

Usage (root, inside the VM):
  python3 netem_gate_p11.py --out <dir> --delay-ms D --loss-pct L [--label smoke|campaign]
                            [--block B] [--rep N]
"""
import argparse
import json
import platform
import subprocess
import sys
import time
import traceback
from pathlib import Path

from mininet.link import TCLink
from mininet.log import setLogLevel
from mininet.net import Mininet
from mininet.node import OVSSwitch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import distributed_prototype_gate as gate  # noqa: E402

PORT_MATCH = (16800, 0xFFF8)  # 16800-16807; peer listen ports 16801-16804


def sh(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return {"cmd": cmd, "rc": r.returncode, "out": r.stdout, "err": r.stderr}


def netem_clear():
    return sh("tc qdisc del dev lo root")


def netem_apply(delay_ms, loss_pct):
    port, mask = PORT_MATCH
    steps = [
        sh("tc qdisc add dev lo root handle 1: prio bands 4 priomap 1 2 2 2 1 2 0 0 1 1 1 1 1 1 1 1"),
        sh(f"tc qdisc add dev lo parent 1:4 handle 40: netem delay {delay_ms}ms loss random {loss_pct}%"),
        sh(f"tc filter add dev lo parent 1: protocol ip prio 1 u32 match ip protocol 6 0xff "
           f"match ip dport {port} 0x{mask:04x} flowid 1:4"),
        sh(f"tc filter add dev lo parent 1: protocol ip prio 2 u32 match ip protocol 6 0xff "
           f"match ip sport {port} 0x{mask:04x} flowid 1:4"),
    ]
    if any(s["rc"] != 0 for s in steps):
        raise RuntimeError(f"tc setup failed: {steps}")
    return steps


def run_repetition(delay_ms, loss_pct):
    setLogLevel("warning")
    subprocess.run(["mn", "-c"], check=False, capture_output=True)
    subprocess.run(["pkill", "-9", "-f", str(gate.CONTROLLER_APP)], check=False, capture_output=True)
    netem_clear()
    time.sleep(0.3)
    out = {"delay_ms": delay_ms, "loss_pct": loss_pct}
    nodes, net = {}, None
    try:
        out["tc_setup"] = netem_apply(delay_ms, loss_pct)
        net = Mininet(topo=gate.ChainTopo(), controller=None, switch=OVSSwitch, link=TCLink, autoSetMacs=True)
        net.start()
        for attempt in range(1, 4):
            try:
                nodes = gate.start_cluster()
                break
            except RuntimeError as exc:
                gate.record_raw("p11_driver", {"event": "cluster_start_attempt_failed", "attempt": attempt,
                                               "detail": str(exc)})
                subprocess.run(["pkill", "-9", "-f", str(gate.CONTROLLER_APP)], check=False, capture_output=True)
                time.sleep(1.0)
                if attempt == 3:
                    raise
        g1 = gate.gate_g1(net, nodes)
        g6 = gate.gate_g6(net, nodes)
        out["tc_stats"] = sh("tc -s qdisc show dev lo")["out"]
        out["tc_filters"] = sh("tc filter show dev lo")["out"]
        out["G1"] = g1
        out["G6"] = g6
        out["pass"] = bool(g1["pass"] and g6["pass"])
    except Exception as exc:
        out.update({"pass": False, "fatal_error": {"type": type(exc).__name__, "message": str(exc),
                                                   "traceback": traceback.format_exc()}})
        gate.record_raw("p11_driver", {"event": "fatal_error", **out["fatal_error"]})
    finally:
        subprocess.run(["iptables", "-D", "INPUT", "-p", "tcp", "--dport", str(gate.PEER_BASE_PORT + 4),
                        "-j", "DROP"], check=False, capture_output=True)
        if nodes:
            gate.stop_cluster(nodes)
        if net is not None:
            net.stop()
        subprocess.run(["mn", "-c"], check=False, capture_output=True)
        netem_clear()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--delay-ms", type=int, required=True)
    ap.add_argument("--loss-pct", type=int, required=True)
    ap.add_argument("--label", default="campaign")
    ap.add_argument("--block", type=int, default=0)
    ap.add_argument("--rep", type=int, default=0)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    result = run_repetition(args.delay_ms, args.loss_pct)
    result.update({"label": args.label, "block": args.block, "rep": args.rep,
                   "environment": {"python": platform.python_version(), "kernel": platform.release()}})
    stem = f"p11_{args.label}_rep{args.rep:03d}_d{args.delay_ms}_l{args.loss_pct}"
    raw = args.out / f"{stem}_raw_events.jsonl"
    with raw.open("w") as h:
        for e in gate._all_raw_events:
            h.write(json.dumps(e) + "\n")
    res = args.out / f"{stem}_result.json"
    res.write_text(json.dumps(result, indent=2) + "\n")
    (args.out / f"{stem}_manifest.json").write_text(json.dumps(
        {"files": {p.name: gate.checksum_file(p) for p in (raw, res)}}, indent=2) + "\n")
    g1, g6 = result.get("G1", {}), result.get("G6", {})
    print(json.dumps({"rep": args.rep, "d": args.delay_ms, "l": args.loss_pct, "pass": result.get("pass"),
                      "g1_median_ms": (g1.get("latency_summary_ms") or {}).get("median"),
                      "g1_n": g1.get("n_apply_events_observed"),
                      "g6_det": g6.get("detection_time_s"), "g6_rec": g6.get("reconvergence_time_s"),
                      "error": (result.get("fatal_error") or {}).get("message")}), flush=True)


if __name__ == "__main__":
    main()
