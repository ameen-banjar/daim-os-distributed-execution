#!/usr/bin/env python3
"""G9: update churn through a partition and heal (one repetition per process).

Implements the pre-specified, frozen protocol G9_CHURN_PROTOCOL.md (DAIM-02
manuscript repository, frozen 2026-11-09 before this code was written).

One repetition: fresh 4-node chain and cluster (reusing distributed_prototype_
gate.py's topology and cluster bring-up unchanged), then h1 sends 160 raw
frames at 20 frames/s, alternating stream A (80 distinct source MACs, each
once) and stream B (one source MAC, 80 times), all to a destination that is
never a source, so every frame is a table miss and a fresh local learn at
node 1. Node 4's peer listen port is blocked from t=1.5 s to t=6.5 s (same
iptables partition as G6). Afterwards the harness checks C1-C4 and computes
the reported metrics. Every raw event is retained.

Usage (root, inside the VM):
  python3 churn_gate_g9.py --out <dir> [--label smoke|campaign] [--rep N]
"""
import argparse
import json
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
import distributed_prototype_gate as gate  # noqa: E402

RATE_HZ = 20.0
N_FRAMES = 160
PARTITION_AT_S = 1.5
HEAL_AT_S = 6.5
WAIT_AFTER_HEAL_S = 15.0
DST_MAC = "02:00:00:00:fe:fe"
ETHERTYPE = 0x88B5
A_MACS = [f"02:a9:00:00:00:{i:02x}" for i in range(1, 81)]
B_MAC = "02:b9:00:00:00:01"
STREAM_MACS = set(A_MACS) | {B_MAC}
ORIGIN = 1
TARGET = 4

# Runs inside h1's network namespace. Prints one JSON line with t0 first,
# then one JSON line per frame actually sent. CLOCK_MONOTONIC is shared
# across network namespaces, so t0 is comparable with the harness clock.
SENDER = r'''
import json, socket, sys, time
iface, dst, ethertype, rate, n = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5])
a_macs = sys.argv[6].split(","); b_mac = sys.argv[7]
def mb(m): return bytes(int(x, 16) for x in m.split(":"))
s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW); s.bind((iface, 0))
t0 = time.monotonic() + 0.5
print(json.dumps({"t0": t0}), flush=True)
for i in range(n):
    src = a_macs[i // 2] if i % 2 == 0 else b_mac
    target = t0 + i / rate
    while True:
        d = target - time.monotonic()
        if d <= 0: break
        time.sleep(min(d, 0.005))
    frame = mb(dst) + mb(src) + ethertype.to_bytes(2, "big") + i.to_bytes(4, "big") + bytes(42)
    s.send(frame)
    print(json.dumps({"i": i, "src": src, "t": time.monotonic()}), flush=True)
'''


def iptables(action, port):
    return subprocess.run(["iptables", action, "INPUT", "-p", "tcp", "--dport", str(port), "-j", "DROP"],
                          check=False, capture_output=True, text=True)


def accepted(node, mac=None):
    return node.events_matching(
        lambda e: e.get("event") == "apply" and e.get("origin_node_id") == ORIGIN
        and e.get("mac") in STREAM_MACS and (mac is None or e.get("mac") == mac)
        and e.get("result") in ("new", "updated"))


def final_records(node):
    final = {}
    for e in accepted(node):
        final[e["mac"]] = (e["origin_node_id"], e["owner_epoch"], e["sequence"])
    return final


def run_repetition():
    setLogLevel("warning")
    subprocess.run(["mn", "-c"], check=False, capture_output=True)
    subprocess.run(["pkill", "-9", "-f", str(gate.CONTROLLER_APP)], check=False, capture_output=True)
    time.sleep(0.3)
    net = Mininet(topo=gate.ChainTopo(), controller=None, switch=OVSSwitch, link=TCLink, autoSetMacs=True)
    nodes = {}
    out = {"gate": "G9"}
    try:
        net.start()
        for attempt in range(1, 4):
            try:
                nodes = gate.start_cluster()
                break
            except RuntimeError as exc:
                gate.record_raw("g9_driver", {"event": "cluster_start_attempt_failed", "attempt": attempt,
                                              "detail": str(exc)})
                subprocess.run(["pkill", "-9", "-f", str(gate.CONTROLLER_APP)], check=False, capture_output=True)
                time.sleep(1.0)
                if attempt == 3:
                    raise
        time.sleep(1.0)  # let initial full-mesh snapshot exchange settle
        target_port = nodes[TARGET].peer_port
        h1 = net.get("h1")
        proc = h1.popen(["python3", "-c", SENDER, h1.defaultIntf().name, DST_MAC, str(ETHERTYPE),
                         str(RATE_HZ), str(N_FRAMES), ",".join(A_MACS), B_MAC],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        t0 = json.loads(proc.stdout.readline())["t0"]
        marks = {}

        def partition_driver():
            time.sleep(max(0.0, t0 + PARTITION_AT_S - time.monotonic()))
            r = iptables("-A", target_port)
            marks["partition_start"] = time.monotonic()
            marks["partition_rc"] = r.returncode
            time.sleep(max(0.0, t0 + HEAL_AT_S - time.monotonic()))
            r = iptables("-D", target_port)
            marks["heal"] = time.monotonic()
            marks["heal_rc"] = r.returncode

        driver = threading.Thread(target=partition_driver)
        driver.start()
        sent = [json.loads(line) for line in proc.stdout if line.strip()]
        proc.wait(timeout=30)
        driver.join()
        gate.record_raw("g9_driver", {"event": "stream_done", "t0": t0, "frames_sent": len(sent), **marks})

        # Ground truth: node-1 local learns of stream MACs on its host port.
        learns = nodes[ORIGIN].events_matching(
            lambda e: e.get("event") == "no_rule" and e.get("in_port") == 1 and e.get("mac_src") in STREAM_MACS)
        learned_a = {e["mac_src"] for e in learns if e["mac_src"] in A_MACS}
        n_b = sum(1 for e in learns if e["mac_src"] == B_MAC)
        sent_a = {f["src"] for f in sent if f["src"] != B_MAC}
        sent_b = sum(1 for f in sent if f["src"] == B_MAC)

        # Wait (bounded) for node 4 to reach node 2's final state.
        heal = marks["heal"]
        deadline = heal + WAIT_AFTER_HEAL_S
        while time.monotonic() < deadline:
            f2, f4 = final_records(nodes[2]), final_records(nodes[TARGET])
            if learned_a <= set(f4) and f4.get(B_MAC) == f2.get(B_MAC) and B_MAC in f2:
                break
            time.sleep(0.05)
        time.sleep(0.5)  # allow trailing duplicate/stale classifications to land

        def b_check(node):
            seqs = [e["sequence"] for e in accepted(node, B_MAC)]
            return {"accepted": len(seqs), "distinct": len(set(seqs)) == len(seqs),
                    "increasing": all(x < y for x, y in zip(seqs, seqs[1:]))}

        c1 = {}
        for n in (2, 3):
            acc_a = {e["mac"] for e in accepted(nodes[n]) if e["mac"] in A_MACS}
            b = b_check(nodes[n])
            c1[n] = {"missing_a": sorted(learned_a - acc_a), **b,
                     "ok": learned_a <= acc_a and b["accepted"] == n_b and b["distinct"] and b["increasing"]}
        f = {n: final_records(nodes[n]) for n in (2, 3, TARGET)}
        max_b2 = max([e["sequence"] for e in accepted(nodes[2], B_MAC)], default=None)
        missing_a4 = sorted(learned_a - set(f[TARGET]))
        c2_ok = not missing_a4 and max_b2 is not None and f[TARGET].get(B_MAC, (0, 0, None))[2] == max_b2
        keys = learned_a | ({B_MAC} if n_b else set())
        disagree = sorted(k for k in keys if not (f[2].get(k) == f[3].get(k) == f[TARGET].get(k)))
        bad_frozen = []
        for n in nodes:
            bad_frozen += [dict(node=n, mac=e["mac"], result=e["result"], origin=e.get("origin_node_id"),
                                from_peer=e.get("from_peer_node_id"))
                           for e in nodes[n].events_matching(
                lambda e: e.get("event") == "apply" and e.get("mac") in STREAM_MACS
                and e.get("result") in ("ownership_conflict", "invalid"))]
        # Deviation D1 (recorded in G9_CHURN_RESULTS.md, decided after smoke rep 2,
        # before the campaign): peers return the origin's own records in their
        # reconnect snapshots, and the origin rejects them as INVALID by design
        # (a node refuses any claim to originate from itself, manuscript Sec. 4.1).
        # Those are counted, not failed. C4 exactly as frozen is still reported.
        self_origin_invalid = [b for b in bad_frozen if b["result"] == "invalid" and b["node"] == ORIGIN
                               and b["origin"] == ORIGIN]
        bad = [b for b in bad_frozen if b not in self_origin_invalid]

        # Reported metrics.
        heal_ns = int(heal * 1e9)
        pre_heal_a = {e["mac_src"] for e in learns if e["mac_src"] in A_MACS and e["recorded_monotonic_s"] < heal}
        pre_heal_b = max([e["sequence"] for e in accepted(nodes[2], B_MAC) if e["learned_at_ns"] < heal_ns],
                         default=None)
        have_a, have_b, catch_up = set(), None, None
        for e in sorted(accepted(nodes[TARGET]), key=lambda e: e["recorded_monotonic_s"]):
            if e["recorded_monotonic_s"] < heal:
                if e["mac"] in A_MACS:
                    have_a.add(e["mac"])
                elif e["mac"] == B_MAC:
                    have_b = e["sequence"]
                continue
            if e["mac"] in A_MACS:
                have_a.add(e["mac"])
            elif e["mac"] == B_MAC:
                have_b = e["sequence"]
            if pre_heal_a <= have_a and (pre_heal_b is None or (have_b is not None and have_b >= pre_heal_b)):
                catch_up = e["recorded_monotonic_s"] - heal
                break
        if catch_up is None and pre_heal_a <= have_a and (pre_heal_b is None or (have_b or -1) >= pre_heal_b):
            catch_up = 0.0
        p_start = marks["partition_start"]
        during = [e for e in accepted(nodes[TARGET]) if p_start <= e["recorded_monotonic_s"] < heal]
        disc = [e["recorded_monotonic_s"] for n in (1, 2, 3) for e in nodes[n].events_matching(
            lambda e: e.get("event") == "lifecycle" and e.get("name") == "disconnected"
            and e.get("recorded_monotonic_s", 0) > p_start)]
        out.update({
            "pass": all(c1[n]["ok"] for n in c1) and c2_ok and not disagree and not bad,
            "C1": c1, "C2": {"ok": c2_ok, "missing_a_at_node4": missing_a4,
                             "node4_final_b_seq": f[TARGET].get(B_MAC, (None, None, None))[2],
                             "node2_max_b_seq": max_b2},
            "C3": {"ok": not disagree, "disagreeing_keys": disagree},
            "C4": {"ok": not bad, "bad_results": bad,
                   "self_origin_invalid_at_origin": len(self_origin_invalid),
                   "ok_as_frozen": not bad_frozen},
            "pass_as_frozen": all(c1[n]["ok"] for n in c1) and c2_ok and not disagree and not bad_frozen,
            "frames_sent": len(sent), "sent_a": len(sent_a), "sent_b": sent_b,
            "learned_a": len(learned_a), "learned_b": n_b,
            "generator_loss": (len(sent_a) - len(learned_a)) + (sent_b - n_b),
            "catch_up_s": catch_up,
            "skipped_intermediate_b_at_node4": (b_check(nodes[2])["accepted"] - b_check(nodes[TARGET])["accepted"]),
            "node4_accepted_during_partition": len(during),
            "detection_s": (min(disc) - p_start) if disc else None,
            "marks": {k: v for k, v in marks.items()}, "t0": t0,
            "sender_stderr": proc.stderr.read()[-2000:],
        })
    except Exception as exc:
        out.update({"pass": False, "fatal_error": {"type": type(exc).__name__, "message": str(exc),
                                                   "traceback": traceback.format_exc()}})
        gate.record_raw("g9_driver", {"event": "fatal_error", **out["fatal_error"]})
    finally:
        iptables("-D", gate.PEER_BASE_PORT + TARGET)
        if nodes:
            gate.stop_cluster(nodes)
        net.stop()
        subprocess.run(["mn", "-c"], check=False, capture_output=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--label", default="campaign")
    ap.add_argument("--rep", type=int, default=0)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    from daim_distributed_node import ablation_from_env
    ablation = ablation_from_env()  # v1.5.0: refuse an unknown DAIM_ABLATION before starting
    result = run_repetition()
    result.update({"label": args.label, "rep": args.rep, "ablation": ablation,
                   "environment": {"python": platform.python_version(), "kernel": platform.release()}})
    stem = f"g9_{args.label}_rep{args.rep:02d}"
    raw = args.out / f"{stem}_raw_events.jsonl"
    with raw.open("w") as h:
        for e in gate._all_raw_events:
            h.write(json.dumps(e) + "\n")
    res = args.out / f"{stem}_result.json"
    res.write_text(json.dumps(result, indent=2) + "\n")
    (args.out / f"{stem}_manifest.json").write_text(json.dumps(
        {"files": {p.name: gate.checksum_file(p) for p in (raw, res)}}, indent=2) + "\n")
    print(json.dumps({k: result.get(k) for k in ("rep", "pass", "generator_loss", "catch_up_s",
                                                 "skipped_intermediate_b_at_node4", "detection_s")}), flush=True)


if __name__ == "__main__":
    main()
