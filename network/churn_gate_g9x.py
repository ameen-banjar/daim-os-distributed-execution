#!/usr/bin/env python3
"""G9X: broadened churn (P3 protocol, experiment E3), one repetition per process.

Implements the frozen protocol protocols/P3_STRENGTHENING_PROTOCOL.md, E3
(frozen 2026-12-09, commit 19064bd in the manuscript repository, before this
code was written). G9's set-up, generalized per origin: each origin o streams
from its own host h_o, alternating stream A (02:a<o>:.., each key once) and
stream B (02:b<o>:00:00:00:01, one key repeated), for 16.0 s at the
condition's rate; node 4's peer port is blocked and healed on the
condition's fixed schedule; condition X4/X5 add netem (delay, loss) on the
peer links (tc on lo, as in P1-1, set before the cluster starts). Every
generator logs every frame it sends. At the final deadline (15 s after the
later of the last heal and the stream end) every node's table is dumped;
C1-C4 and the metrics are computed by g9x_eval.evaluate(). Every raw event
is retained.

Usage (root, inside the VM):
  python3 churn_gate_g9x.py --cond X1..X5 --out <dir> [--label smoke|campaign] [--rep N]
"""
import argparse
import json
import os
import platform
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from mininet.link import TCLink
from mininet.log import setLogLevel
from mininet.net import Mininet
from mininet.node import OVSSwitch

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["DAIM_P3_OBSERVE"] = "1"         # local_learn identities and table dumps (observation only)
os.environ["DAIM_DUMP_MAX_ENTRIES"] = "10000"  # full tables in the deadline dumps
import distributed_prototype_gate as gate  # noqa: E402
import g9x_eval as ev  # noqa: E402
from daim_distributed_node import ablation_from_env  # noqa: E402
from netem_gate_p11 import netem_apply, netem_clear, sh  # noqa: E402

START_DELAY_S = 1.0  # t0 is this far after the senders are launched

# Runs inside h_o's namespace. CLOCK_MONOTONIC is shared across network
# namespaces, so the harness's t0 is valid here. One JSON line per frame
# actually sent (the generator's own send log).
SENDER = r'''
import json, socket, sys, time
iface, dst, t0, rate, n, origin, n_a = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6]), int(sys.argv[7])
def mb(m): return bytes(int(x, 16) for x in m.split(":"))
a = ["02:a%d:00:00:%02x:%02x" % (origin, i >> 8, i & 0xff) for i in range(1, n_a + 1)]
b = "02:b%d:00:00:00:01" % origin
s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW); s.bind((iface, 0))
for i in range(n):
    src = a[i // 2] if i % 2 == 0 else b
    target = t0 + i / rate
    while True:
        d = target - time.monotonic()
        if d <= 0: break
        time.sleep(min(d, 0.002))
    s.send(mb(dst) + mb(src) + (0x88B5).to_bytes(2, "big") + i.to_bytes(4, "big") + bytes(42))
    print(json.dumps({"i": i, "src": src, "t": time.monotonic()}), flush=True)
'''


def iptables(action, port):
    return subprocess.run(["iptables", action, "INPUT", "-p", "tcp", "--dport", str(port), "-j", "DROP"],
                          check=False, capture_output=True, text=True)


def run_repetition(cond_name):
    cond = ev.CONDITIONS[cond_name]
    setLogLevel("warning")
    subprocess.run(["mn", "-c"], check=False, capture_output=True)
    subprocess.run(["pkill", "-9", "-f", str(gate.CONTROLLER_APP)], check=False, capture_output=True)
    netem_clear()
    time.sleep(0.3)
    out = {"gate": "G9X", "cond": cond_name, "cond_spec": cond}
    nodes, net = {}, None
    target_port = gate.PEER_BASE_PORT + ev.TARGET
    try:
        if cond["netem"]:
            out["tc_setup"] = netem_apply(*cond["netem"])
        net = Mininet(topo=gate.ChainTopo(), controller=None, switch=OVSSwitch, link=TCLink, autoSetMacs=True)
        net.start()
        for attempt in range(1, 4):
            try:
                nodes = gate.start_cluster()
                break
            except RuntimeError as exc:
                gate.record_raw("g9x_driver", {"event": "cluster_start_attempt_failed", "attempt": attempt,
                                               "detail": str(exc)})
                subprocess.run(["pkill", "-9", "-f", str(gate.CONTROLLER_APP)], check=False, capture_output=True)
                time.sleep(1.0)
                if attempt == 3:
                    raise
        time.sleep(1.0)  # let the initial full-mesh snapshot exchange settle

        rate = cond["rate"]
        n = ev.n_frames(rate)
        n_a = len(ev.a_macs(1, rate))
        t0 = time.monotonic() + START_DELAY_S
        procs, sent = {}, {}
        for o in cond["origins"]:
            h = net.get(f"h{o}")
            procs[o] = h.popen(["python3", "-c", SENDER, h.defaultIntf().name, ev.DST_MAC, repr(t0),
                                str(rate), str(n), str(o), str(n_a)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            sent[o] = []

        def collect(o):
            for line in procs[o].stdout:
                if line.strip():
                    sent[o].append(json.loads(line))

        readers = [threading.Thread(target=collect, args=(o,)) for o in procs]
        for r in readers:
            r.start()

        marks = {"blocks": [], "heals": [], "block_rc": [], "heal_rc": []}
        for b, h in cond["partitions"]:
            time.sleep(max(0.0, t0 + b - time.monotonic()))
            marks["block_rc"].append(iptables("-A", target_port).returncode)
            marks["blocks"].append(time.monotonic())
            time.sleep(max(0.0, t0 + h - time.monotonic()))
            marks["heal_rc"].append(iptables("-D", target_port).returncode)
            marks["heals"].append(time.monotonic())
        for r in readers:
            r.join(timeout=60)
        stderr = {}
        for o, p in procs.items():
            p.wait(timeout=30)
            stderr[str(o)] = p.stderr.read()[-2000:]
        gate.record_raw("g9x_driver", {"event": "stream_done", "t0": t0,
                                       "frames_sent": {str(o): len(v) for o, v in sent.items()}, **marks})

        deadline = t0 + ev.deadline_offset_s(cond)
        time.sleep(max(0.0, deadline - time.monotonic()))
        token = f"g9x-{time.monotonic_ns()}"
        dumps, dump_times = {}, {}
        for i in ev.NODES:
            d = nodes[i].request_dump(token, timeout_s=10.0)
            dumps[i] = d.get("entries") if d else None
            dump_times[str(i)] = (d["recorded_monotonic_s"] - deadline) if d else None
        if cond["netem"]:
            out["tc_stats"] = sh("tc -s qdisc show dev lo")["out"]

        events = {i: nodes[i].events_matching(lambda e: True) for i in ev.NODES}
        result = ev.evaluate(cond, events, sent, marks, dumps, t0 + ev.STREAM_S)
        out.update(result)
        out.update({"t0": t0, "deadline": deadline, "marks": marks, "dump_after_deadline_s": dump_times,
                    "sender_stderr": stderr,
                    "send_log": {str(o): v for o, v in sent.items()}})
    except Exception as exc:
        out.update({"pass": False, "fatal_error": {"type": type(exc).__name__, "message": str(exc),
                                                   "traceback": traceback.format_exc()}})
        gate.record_raw("g9x_driver", {"event": "fatal_error", **out["fatal_error"]})
    finally:
        iptables("-D", target_port)
        if nodes:
            gate.stop_cluster(nodes)
        if net is not None:
            net.stop()
        subprocess.run(["mn", "-c"], check=False, capture_output=True)
        netem_clear()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cond", choices=sorted(ev.CONDITIONS), required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--label", default="campaign")
    ap.add_argument("--rep", type=int, default=0)
    args = ap.parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    gate.RESULTS_DIR = args.out
    gate.DUMP_DIR = args.out / f"dump_requests_{gate.RUN_TIMESTAMP}"
    gate.DUMP_DIR.mkdir(parents=True, exist_ok=True)
    ablation = ablation_from_env()
    result = run_repetition(args.cond)
    result.update({"label": args.label, "rep": args.rep, "ablation": ablation,
                   "environment": {"python": platform.python_version(), "kernel": platform.release()}})
    stem = f"g9x_{args.cond}_{args.label}_rep{args.rep:02d}"
    raw = args.out / f"{stem}_raw_events.jsonl"
    with raw.open("w") as h:
        for e in gate._all_raw_events:
            h.write(json.dumps(e) + "\n")
    res = args.out / f"{stem}_result.json"
    res.write_text(json.dumps(result, indent=2) + "\n")
    (args.out / f"{stem}_manifest.json").write_text(json.dumps(
        {"files": {p.name: gate.checksum_file(p) for p in (raw, res)}}, indent=2) + "\n")
    print(json.dumps({"rep": args.rep, "cond": args.cond, "pass": result.get("pass"),
                      "C2_C3": result.get("C2_C3_all_origins"),
                      "catch_up": [p.get("catch_up_s") for p in result.get("partitions", [])],
                      "final_state_s": result.get("final_state_s"),
                      "loss": {o: v.get("generator_loss") for o, v in result.get("per_origin", {}).items()}}),
          flush=True)


if __name__ == "__main__":
    main()
