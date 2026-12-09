#!/usr/bin/env python3
"""G7P: populated-state scaling (P3 protocol, experiment E2), one bring-up per process.

Implements the frozen protocol protocols/P3_STRENGTHENING_PROTOCOL.md, E2
(frozen 2026-12-09, commit 19064bd in the manuscript repository, before this
code was written). Reuses scaling_prototype_gate.py's topology, staged node
launch and barrier release unchanged.

One bring-up of N nodes with L populated records:
  - Each node i pre-loads K = floor(L/N) local records 02:c0:00:<i>:<j>
    (j = 1..K) through the normal local-learn path, inside its own process,
    before its switch connects and before any peer is dialed
    (DAIM_PRELOAD_K; daim_distributed_controller.py), so origin i assigns
    sequences 1..K under its epoch.
  - The reference set is computed here from that specification alone:
    MAC, origin, epoch, sequence, owner DPID (0: the learning app is
    initialized with DPID 0, daim_distributed_node.py) and owner port (the
    host port, 1). Its canonical digest is daim_distributed_node.
    canonical_digest().
  - Each node emits "table_complete" the first time its record count equals
    N*K after an imported snapshot (DAIM_EXPECTED_TOTAL), with its own
    digest and the CLOCK_MONOTONIC time of the count check. A node is
    complete only if that digest equals the reference digest.
  - Populated-state convergence = barrier release -> the last node's
    matching table_complete (L > 0). Mesh-startup time = barrier release ->
    every node has snapshot_received from all N-1 peers (as in G7) for every
    cell. Deadline 30 s after barrier release.
  - At the end every node's table is dumped once more (count, digest,
    transport counters); a node whose final digest differs from the
    reference is dumped again in full to count the reference records held.
Per-entry "apply" events are switched off (DAIM_SUPPRESS_APPLY_EVENTS=1) in
every cell, L = 0 included, so the node writes no per-entry output. Host
IPv6 is disabled after the network starts, so no host traffic adds records
outside the reference set.

Usage (root, inside the VM):
  python3 populated_scaling_g7p.py --n N --load L --out <dir> [--label smoke|campaign] [--rep R]
"""
import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

from mininet.link import TCLink
from mininet.log import setLogLevel
from mininet.net import Mininet
from mininet.node import OVSSwitch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scaling_prototype_gate as sg  # noqa: E402
from daim_distributed_node import ablation_from_env, canonical_digest, mac_bytes_to_str, preload_mac  # noqa: E402

DEADLINE_S = 30.0
DUMP_TIMEOUT_S = 15.0
OWNER_DPID = 0
HOST_PORT = 1


def reference_set(n, k, epoch=sg.DEFAULT_OWNER_EPOCH):
    return [{"mac": mac_bytes_to_str(bytes(preload_mac(i, j))), "origin_node_id": i, "owner_epoch": epoch,
             "sequence": j, "owner_dpid": OWNER_DPID, "owner_port": HOST_PORT}
            for i in range(1, n + 1) for j in range(1, k + 1)]


def write_token(path, token):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(token)
    os.replace(tmp, path)


def latest(node, pred):
    found = node.events_matching(pred)
    return found[-1] if found else None


def run_bringup(n, load):
    k = load // n
    total = n * k
    ref = reference_set(n, k)
    ref_digest = canonical_digest(ref)
    ref_keys = {r["mac"]: r for r in ref}
    dump_fd, dump_file = tempfile.mkstemp(prefix="daim_g7p_dump_")
    os.close(dump_fd)
    os.remove(dump_file)
    os.environ.update({
        "DAIM_PRELOAD_K": str(k),
        "DAIM_EXPECTED_TOTAL": str(total),
        "DAIM_SUPPRESS_APPLY_EVENTS": "1",
        "DAIM_DUMP_REQUEST_FILE": dump_file,
    })
    out = {"gate": "G7P", "n_nodes": n, "load": load, "k_per_node": k, "reference_total": total,
           "reference_digest": ref_digest}
    setLogLevel("warning")
    subprocess.run(["mn", "-c"], check=False, capture_output=True)
    subprocess.run(["pkill", "-9", "-f", str(sg.CONTROLLER_APP)], check=False, capture_output=True)
    time.sleep(0.3)
    net, nodes, barrier_path = None, {}, None
    try:
        net = Mininet(topo=sg.ChainTopo(n=n), controller=None, switch=OVSSwitch, link=TCLink, autoSetMacs=True)
        net.start()
        for h in net.hosts:
            h.cmd("sysctl -qw net.ipv6.conf.all.disable_ipv6=1 net.ipv6.conf.default.disable_ipv6=1")
        ready_timeout = sg.READY_TIMEOUT_BASE_S + sg.READY_TIMEOUT_PER_NODE_S * n
        nodes, barrier_path = sg.build_cluster(n, ready_timeout)
        preload = {str(i): (latest(nd, lambda e: e.get("event") == "preload_done") or {}).get("record_count")
                   for i, nd in nodes.items()}
        out["preload_record_count"] = preload
        out["preload_ok"] = all(v == (k if k else None) for v in preload.values()) if k else True

        Path(barrier_path).touch()
        release = time.monotonic()
        deadline = release + DEADLINE_S
        mesh_detected = None
        while time.monotonic() < deadline:
            mesh = all(len(nd.events_matching(
                lambda e: e.get("event") == "lifecycle" and e.get("name") == "snapshot_received"
                and e.get("recorded_monotonic_s", 0) >= release)) >= n - 1 for nd in nodes.values())
            if mesh and mesh_detected is None:
                mesh_detected = time.monotonic()
            done = all(nd.events_matching(lambda e: e.get("event") == "table_complete")
                       for nd in nodes.values()) if total else True
            if mesh_detected is not None and done:
                break
            time.sleep(0.001)
        out["mesh_startup_s"] = (mesh_detected - release) if mesh_detected is not None else None
        last_snap = [e["recorded_monotonic_s"] for nd in nodes.values() for e in nd.events_matching(
            lambda e: e.get("event") == "lifecycle" and e.get("name") == "snapshot_received"
            and e.get("recorded_monotonic_s", 0) >= release)]
        out["mesh_last_snapshot_event_s"] = (max(last_snap) - release) if mesh_detected is not None else None

        complete = {}
        for i, nd in nodes.items():
            tc = latest(nd, lambda e: e.get("event") == "table_complete")
            complete[str(i)] = None if tc is None else {
                "digest_match": tc["digest"] == ref_digest, "count": tc["count"],
                "t_count_s": tc["t_count_monotonic"] - release,
                "recorded_s": tc["recorded_monotonic_s"] - release,
                "within_deadline": tc["t_count_monotonic"] <= deadline}
        out["table_complete"] = complete
        if total:
            all_ok = all(c and c["digest_match"] and c["within_deadline"] for c in complete.values())
            out["all_complete_matching"] = all_ok
            out["convergence_s"] = max(c["t_count_s"] for c in complete.values()) if all_ok else None
            out["n_complete_matching"] = sum(1 for c in complete.values()
                                             if c and c["digest_match"] and c["within_deadline"])
        else:
            out["all_complete_matching"] = None
            out["convergence_s"] = None

        # Final re-check of every node's content.
        token = f"final-{time.monotonic_ns()}"
        write_token(dump_file, token)
        final = {}
        for i, nd in nodes.items():
            d = nd.wait_for(lambda e: e.get("event") == "table_dump" and e.get("token") == token, DUMP_TIMEOUT_S)
            final[str(i)] = None if d is None else {
                "count": d["count"], "digest_match": d["digest"] == ref_digest,
                "transport_stats": d.get("transport_stats")}
        bad = [i for i, f in final.items() if f is None or not f["digest_match"]]
        if bad:
            full_token = f"final-{time.monotonic_ns()}:full"
            write_token(dump_file, full_token)
            for i in bad:
                d = nodes[int(i)].wait_for(lambda e: e.get("event") == "table_dump"
                                           and e.get("token") == full_token, DUMP_TIMEOUT_S)
                if d is not None and final[i] is not None:
                    held = sum(1 for e in d.get("entries", [])
                               if e["mac"] in ref_keys and canonical_digest([e]) == canonical_digest([ref_keys[e["mac"]]]))
                    final[i]["reference_records_held"] = held
                    final[i]["extra_records"] = sum(1 for e in d.get("entries", []) if e["mac"] not in ref_keys)
        out["final"] = final
        out["final_all_match"] = all(f is not None and f["digest_match"] for f in final.values())
        if total and out["all_complete_matching"]:
            out["content_unchanged_after_complete"] = out["final_all_match"]
        stats = [f["transport_stats"] for f in final.values() if f and f.get("transport_stats")]
        out["snapshot_entries_sent_total"] = sum(s["snapshot_entries_sent"] for s in stats)
        out["bytes_sent_total"] = sum(s["bytes_sent"] for s in stats)
        out["overflow_forced_reconnects_total"] = sum(s["deferred_updates_overflow_forced_reconnects"] for s in stats)
        out["disconnects_total"] = sum(len(nd.events_matching(
            lambda e: e.get("event") == "lifecycle" and e.get("name") == "disconnected"
            and e.get("recorded_monotonic_s", 0) >= release)) for nd in nodes.values())
        out["pass"] = bool(out["mesh_startup_s"] is not None and out["preload_ok"]
                           and (out["all_complete_matching"] if total else True) and out["final_all_match"])
    except Exception as exc:
        out.update({"pass": False, "fatal_error": {"type": type(exc).__name__, "message": str(exc),
                                                   "traceback": traceback.format_exc()}})
        sg.record_raw("g7p_driver", {"event": "fatal_error", **out["fatal_error"]})
    finally:
        if nodes:
            sg.stop_cluster(nodes)
        if net is not None:
            net.stop()
        subprocess.run(["mn", "-c"], check=False, capture_output=True)
        for p in (barrier_path, dump_file, dump_file + ".tmp"):
            if p and os.path.exists(p):
                os.remove(p)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n", type=int, required=True, choices=(2, 4, 8, 16, 32))
    ap.add_argument("--load", type=int, required=True, choices=(0, 512, 3968))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--label", default="campaign")
    ap.add_argument("--rep", type=int, default=0)
    args = ap.parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    ablation = ablation_from_env()
    result = run_bringup(args.n, args.load)
    result.update({"label": args.label, "rep": args.rep, "ablation": ablation,
                   "environment": {"python": platform.python_version(), "kernel": platform.release()}})
    stem = f"g7p_n{args.n:02d}_l{args.load:04d}_{args.label}_rep{args.rep:02d}"
    raw = args.out / f"{stem}_raw_events.jsonl"
    with raw.open("w") as h:
        for e in sg._all_raw_events:
            h.write(json.dumps(e) + "\n")
    res = args.out / f"{stem}_result.json"
    res.write_text(json.dumps(result, indent=2) + "\n")
    (args.out / f"{stem}_manifest.json").write_text(json.dumps(
        {"files": {p.name: sg.checksum_file(p) for p in (raw, res)}}, indent=2) + "\n")
    print(json.dumps({k: result.get(k) for k in ("rep", "n_nodes", "load", "pass", "mesh_startup_s",
                                                 "convergence_s", "n_complete_matching", "final_all_match")}),
          flush=True)


if __name__ == "__main__":
    main()
