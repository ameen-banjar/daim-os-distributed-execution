#!/usr/bin/env python3
"""G10: durable epoch and safe restart (P3 protocol, experiment E4), one
repetition per process.

Implements the frozen protocol protocols/P3_STRENGTHENING_PROTOCOL.md, E4
(frozen 2026-12-09, commit 19064bd in the manuscript repository, before this
code was written).

One repetition, fresh 4-node chain and cluster (distributed_prototype_gate.py's
topology and bring-up):
  1. Block node 4's peer port (as in G6): node 4 sees nothing of steps 2-4.
  2. h2 sends 20 frames with distinct synthetic source MACs, then one frame
     from key X. Origin 2 learns X under identity (e, s); nodes 1 and 3
     accept it.
  3. kill -9 node 2's process; restart it on the same switch, same node id.
  4. h2 sends one frame from X again; origin 2 learns X again, under epoch
     e (R0, control: DAIM_OWNER_EPOCH as in v1.4.0) or e + 1 (R1:
     DAIM_EPOCH_FILE, a durable epoch per node).
  5. Unblock node 4; wait 15 s, then read every node's record of X from its
     own table dump. (Node 4 re-synchronizes only over connections that
     broke during the block; a peer that sent node 4 nothing during the
     block keeps its connection, so the wait is a fixed 15 s and the peers
     node 4 did re-synchronize with are recorded.)
Pre-check (before the outcome is read): R0, the post-restart identity has
the same epoch and a lower sequence; R1, its epoch is e + 1. Measured:
receivers 1 and 3, classification of the post-restart update; receivers 1,
3, 4, final record of X (from each node's own table dump) and whether node
4 transiently held the post-restart record; node 2's own final record,
reported separately. Every raw event is retained.

Usage (root, inside the VM):
  python3 restart_gate_g10.py --mode R0|R1 --out <dir> [--label smoke|campaign] [--rep N]
"""
import argparse
import json
import os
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
os.environ["DAIM_P3_OBSERVE"] = "1"  # local_learn identities and table dumps (observation only)
import distributed_prototype_gate as gate  # noqa: E402
from daim_distributed_node import ablation_from_env  # noqa: E402

ORIGIN = 2
TARGET = 4
RECEIVERS_LIVE = (1, 3)
FILLER_MACS = [f"02:d1:00:00:00:{i:02x}" for i in range(1, 21)]
KEY_X = "02:d0:00:00:00:01"
FRAME_GAP_S = 0.05
WAIT_AFTER_UNBLOCK_S = 15.0
STEP_TIMEOUT_S = 10.0

SENDER = r'''
import socket, sys, time
iface, gap = sys.argv[1], float(sys.argv[2])
macs = sys.argv[3].split(",")
def mb(m): return bytes(int(x, 16) for x in m.split(":"))
s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW); s.bind((iface, 0))
for i, src in enumerate(macs):
    s.send(mb("ff:ff:ff:ff:ff:ff") + mb(src) + (0x88B5).to_bytes(2, "big") + i.to_bytes(4, "big") + bytes(42))
    time.sleep(gap)
print(len(macs))
'''


def iptables(action, port):
    return subprocess.run(["iptables", action, "INPUT", "-p", "tcp", "--dport", str(port), "-j", "DROP"],
                          check=False, capture_output=True, text=True)


def send_frames(host, macs):
    return host.cmd(f"python3 -c '{SENDER}' {host.defaultIntf().name} {FRAME_GAP_S} {','.join(macs)}").strip()


def identity(e):
    return [e["origin_node_id"], e["owner_epoch"], e["sequence"]] if e else None


def wait_learn(node, mac, after_s, timeout_s=STEP_TIMEOUT_S):
    return node.wait_for(lambda e: e.get("event") == "local_learn" and e.get("mac") == mac
                         and e.get("recorded_monotonic_s", 0) > after_s, timeout_s)


def wait_apply(node, mac, ident, timeout_s=STEP_TIMEOUT_S):
    return node.wait_for(lambda e: e.get("event") == "apply" and e.get("mac") == mac
                         and identity(e) == ident, timeout_s)


def wait_snapshots(node, peers, after_s, deadline_s):
    """True once `node` logged snapshot_received from every peer in `peers`
    after `after_s`, polling until monotonic time `deadline_s`."""
    while True:
        got = {e.get("peer_node_id") for e in node.events_matching(
            lambda e: e.get("event") == "lifecycle" and e.get("name") == "snapshot_received"
            and e.get("recorded_monotonic_s", 0) > after_s)}
        if set(peers) <= got:
            return True
        if time.monotonic() >= deadline_s:
            return False
        time.sleep(0.02)


def held_record(node, mac, token):
    dump = node.request_dump(token)
    if dump is None or dump.get("entries") is None:
        return {"dump_ok": False, "identity": None}
    rec = next((e for e in dump["entries"] if e.get("mac") == mac), None)
    return {"dump_ok": True, "identity": identity(rec), "is_local": rec.get("is_local") if rec else None}


def run_repetition(mode, out_dir):
    setLogLevel("warning")
    subprocess.run(["mn", "-c"], check=False, capture_output=True)
    subprocess.run(["pkill", "-9", "-f", str(gate.CONTROLLER_APP)], check=False, capture_output=True)
    time.sleep(0.3)
    epoch_dir = out_dir / f"epochs_{gate.RUN_TIMESTAMP}"
    extra_env = {}
    if mode == "R1":
        epoch_dir.mkdir(parents=True, exist_ok=True)
        extra_env = {i: {"DAIM_EPOCH_FILE": str(epoch_dir / f"node{i}.epoch")} for i in range(1, gate.N_NODES + 1)}
    net = Mininet(topo=gate.ChainTopo(), controller=None, switch=OVSSwitch, link=TCLink, autoSetMacs=True)
    nodes = {}
    out = {"gate": "G10", "mode": mode}
    target_port = gate.PEER_BASE_PORT + TARGET
    try:
        net.start()
        for attempt in range(1, 4):
            try:
                nodes = gate.start_cluster(extra_env_by_node=extra_env)
                break
            except RuntimeError as exc:
                gate.record_raw("g10_driver", {"event": "cluster_start_attempt_failed", "attempt": attempt,
                                               "detail": str(exc)})
                subprocess.run(["pkill", "-9", "-f", str(gate.CONTROLLER_APP)], check=False, capture_output=True)
                time.sleep(1.0)
                if attempt == 3:
                    raise
        time.sleep(1.0)  # let the initial full-mesh snapshot exchange settle
        h2 = net.get("h2")

        # 1. partition node 4
        r = iptables("-A", target_port)
        t_block = time.monotonic()
        gate.record_raw("g10_driver", {"event": "block", "rc": r.returncode})

        # 2. 20 filler frames, then X
        out["sender_output_pre"] = send_frames(h2, FILLER_MACS + [KEY_X])
        pre = wait_learn(nodes[ORIGIN], KEY_X, t_block)
        pre_id = identity(pre)
        out["pre_identity"] = pre_id
        out["pre_accepted_by"] = {str(i): bool(pre_id and wait_apply(nodes[i], KEY_X, pre_id))
                                  for i in RECEIVERS_LIVE}

        # 3. kill -9 and restart node 2
        old = nodes[ORIGIN]
        old.kill()
        t_kill = time.monotonic()
        gate.record_raw("g10_driver", {"event": "killed", "node": ORIGIN, "returncode": old.proc.returncode})
        nodes[ORIGIN] = gate.NodeProcess(ORIGIN, gate.DEFAULT_OWNER_EPOCH, gate.peer_addrs_for(ORIGIN),
                                         extra_env.get(ORIGIN))
        subprocess.run(["ovs-vsctl", "set-controller", f"s{ORIGIN}",
                        f"tcp:127.0.0.1:{nodes[ORIGIN].ofp_port}"], check=True)
        ready = nodes[ORIGIN].wait_for(lambda e: e.get("event") == "ready", gate.READY_TIMEOUT_S)
        if ready is None:
            raise RuntimeError("restarted node 2 never became ready")
        out["restart_ready_after_kill_s"] = ready["recorded_monotonic_s"] - t_kill
        epoch_evt = nodes[ORIGIN].events_matching(lambda e: e.get("event") == "epoch_store")
        out["restart_epoch_store"] = epoch_evt[-1].get("owner_epoch") if epoch_evt else None
        out["restart_resynced_with_1_3"] = wait_snapshots(nodes[ORIGIN], RECEIVERS_LIVE, t_kill,
                                                         time.monotonic() + 20.0)

        # 4. X again
        t_post = time.monotonic()
        out["sender_output_post"] = send_frames(h2, [KEY_X])
        post = wait_learn(nodes[ORIGIN], KEY_X, t_post)
        post_id = identity(post)
        out["post_identity"] = post_id
        if pre_id and post_id:
            if mode == "R0":
                precheck = post_id[1] == pre_id[1] and post_id[2] < pre_id[2]
            else:
                precheck = post_id[1] == pre_id[1] + 1
        else:
            precheck = False
        out["precheck_ok"] = precheck
        classification = {}
        for i in RECEIVERS_LIVE:
            e = wait_apply(nodes[i], KEY_X, post_id) if post_id else None
            classification[str(i)] = e.get("result") if e else None
        out["classification"] = classification

        # 5. unblock node 4, wait 15 s
        r = iptables("-D", target_port)
        t_unblock = time.monotonic()
        gate.record_raw("g10_driver", {"event": "unblock", "rc": r.returncode})
        time.sleep(max(0.0, t_unblock + WAIT_AFTER_UNBLOCK_S - time.monotonic()))
        out["node4_snapshot_received_from"] = sorted({e.get("peer_node_id") for e in nodes[TARGET].events_matching(
            lambda e: e.get("event") == "lifecycle" and e.get("name") == "snapshot_received"
            and e.get("recorded_monotonic_s", 0) > t_unblock)})
        token = f"g10-{time.monotonic_ns()}"
        final = {str(i): held_record(nodes[i], KEY_X, token) for i in range(1, gate.N_NODES + 1)}
        out["final"] = final
        out["node4_transient_post"] = bool(post_id and nodes[TARGET].events_matching(
            lambda e: e.get("event") == "apply" and e.get("mac") == KEY_X and identity(e) == post_id
            and e.get("result") in ("new", "updated")))
        expected_final = pre_id if mode == "R0" else post_id
        expected_class = "stale_rejected" if mode == "R0" else "updated"
        out["receivers_final_as_predicted"] = {
            str(i): final[str(i)]["identity"] == expected_final for i in (1, 3, 4)}
        out["origin_final_is_post"] = final[str(ORIGIN)]["identity"] == post_id
        out["prediction_met"] = bool(
            precheck and all(classification[str(i)] == expected_class for i in RECEIVERS_LIVE)
            and all(out["receivers_final_as_predicted"].values()))
    except Exception as exc:
        out.update({"prediction_met": False,
                    "fatal_error": {"type": type(exc).__name__, "message": str(exc),
                                    "traceback": traceback.format_exc()}})
        gate.record_raw("g10_driver", {"event": "fatal_error", **out["fatal_error"]})
    finally:
        iptables("-D", target_port)
        if nodes:
            gate.stop_cluster(nodes)
        net.stop()
        subprocess.run(["mn", "-c"], check=False, capture_output=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=("R0", "R1"), required=True)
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
    result = run_repetition(args.mode, args.out)
    result.update({"label": args.label, "rep": args.rep, "ablation": ablation,
                   "environment": {"python": platform.python_version(), "kernel": platform.release()}})
    stem = f"g10_{args.mode}_{args.label}_rep{args.rep:02d}"
    raw = args.out / f"{stem}_raw_events.jsonl"
    with raw.open("w") as h:
        for e in gate._all_raw_events:
            h.write(json.dumps(e) + "\n")
    res = args.out / f"{stem}_result.json"
    res.write_text(json.dumps(result, indent=2) + "\n")
    (args.out / f"{stem}_manifest.json").write_text(json.dumps(
        {"files": {p.name: gate.checksum_file(p) for p in (raw, res)}}, indent=2) + "\n")
    print(json.dumps({k: result.get(k) for k in ("rep", "mode", "precheck_ok", "classification",
                                                 "prediction_met", "pre_identity", "post_identity")}),
          flush=True)


if __name__ == "__main__":
    main()
