"""G9X evaluation (P3 protocol, experiment E3): criteria C1-C4 per origin and
the reported metrics, computed from one repetition's retained evidence.

Pure functions with no Mininet or Os-Ken dependency, so they can be unit-
tested (test_g9x_eval.py) and re-run later on retained raw events.

Inputs:
  cond     one of CONDITIONS (origins, rate, partitions, netem)
  events   {node_id: [event dicts]} as the harness recorded them (each has
           recorded_monotonic_s; local_learn/apply carry origin_node_id,
           owner_epoch, sequence, learned_at_ns, applied_at_ns)
  sent     {origin: [{"i", "src", "t"}]} -- each generator's own send log
  marks    {"blocks": [t...], "heals": [t...]} harness monotonic times
  dumps    {node_id: [entries] or None} -- each node's table at the deadline
  stream_end_s  monotonic time the stream ended (t0 + STREAM_S)
"""

STREAM_S = 16.0
DST_MAC = "02:00:00:00:fe:fe"
TARGET = 4
NODES = (1, 2, 3, 4)
WAIT_AFTER_LAST_S = 15.0

CONDITIONS = {
    "X1": {"origins": (1, 2, 3), "rate": 20.0, "partitions": ((3.0, 8.0),), "netem": None},
    "X2": {"origins": (1,), "rate": 100.0, "partitions": ((3.0, 8.0),), "netem": None},
    "X3": {"origins": (1,), "rate": 20.0, "partitions": ((3.0, 8.0), (11.0, 16.0)), "netem": None},
    "X4": {"origins": (1,), "rate": 20.0, "partitions": ((3.0, 8.0),), "netem": (20, 1.0)},
    "X5": {"origins": (1, 2, 3), "rate": 100.0, "partitions": ((3.0, 8.0), (11.0, 16.0)), "netem": (20, 1.0)},
}


def n_frames(rate):
    return int(round(rate * STREAM_S))


def a_macs(origin, rate):
    """Stream A keys of `origin`: one per even frame, each sent once."""
    n_a = (n_frames(rate) + 1) // 2
    return [f"02:a{origin}:00:00:{i >> 8:02x}:{i & 0xff:02x}" for i in range(1, n_a + 1)]


def b_mac(origin):
    return f"02:b{origin}:00:00:00:01"


def frame_source(origin, rate, i):
    """Frame i alternates A, B, A, B, ... (as in G9)."""
    return a_macs(origin, rate)[i // 2] if i % 2 == 0 else b_mac(origin)


def deadline_offset_s(cond):
    """Final deadline, relative to t0: 15 s after the later of the last heal
    and the end of the stream."""
    return max(cond["partitions"][-1][1], STREAM_S) + WAIT_AFTER_LAST_S


def _ident(e):
    return (e["origin_node_id"], e["owner_epoch"], e["sequence"])


def _ver(ident):
    return (ident[1], ident[2])


def evaluate(cond, events, sent, marks, dumps, stream_end_s):
    origins = cond["origins"]
    rate = cond["rate"]
    keys_of = {o: set(a_macs(o, rate)) | {b_mac(o)} for o in origins}
    all_stream = set().union(*keys_of.values())

    def accepted(node, origin, macs=None):
        return [e for e in events.get(node, [])
                if e.get("event") == "apply" and e.get("origin_node_id") == origin
                and e.get("result") in ("new", "updated")
                and e.get("mac") in (macs if macs is not None else keys_of[origin])]

    def held(node):
        entries = dumps.get(node)
        if entries is None:
            return None
        return {e["mac"]: _ident(e) for e in entries if e.get("mac") in all_stream}

    held_by = {n: held(n) for n in NODES}
    per_origin = {}
    learned_all = {}
    for o in origins:
        a_set, bm = set(a_macs(o, rate)), b_mac(o)
        learns = [e for e in events.get(o, [])
                  if e.get("event") == "local_learn" and e.get("mac") in keys_of[o] and e.get("in_port") == 1]
        learned_a = {}
        for e in learns:
            if e["mac"] in a_set:
                learned_a.setdefault(e["mac"], _ident(e))
        learned_b = [_ident(e) for e in learns if e["mac"] == bm]
        learned_all[o] = (learns, learned_a, learned_b)
        no_rule_host = sum(1 for e in events.get(o, []) if e.get("event") == "no_rule"
                           and e.get("in_port") == 1 and e.get("mac_src") in keys_of[o])
        sent_o = sent.get(o, [])
        sent_a = {f["src"] for f in sent_o if f["src"] in a_set}
        sent_b = sum(1 for f in sent_o if f["src"] == bm)
        latest_b = max(learned_b, key=_ver) if learned_b else None

        # C1: never-partitioned peers accept every learned update of o.
        c1 = {}
        for n in [x for x in (1, 2, 3) if x != o]:
            acc = accepted(n, o)
            acc_ids = {_ident(e) for e in acc}
            missing = sorted(set(learned_a.values()) - acc_ids) + sorted(set(learned_b) - acc_ids)
            b_seq = [_ver(_ident(e)) for e in sorted(acc, key=lambda e: e["recorded_monotonic_s"])
                     if e["mac"] == bm]
            distinct = len(set(b_seq)) == len(b_seq)
            increasing = all(x < y for x, y in zip(b_seq, b_seq[1:]))
            c1[str(n)] = {"missing": [list(m) for m in missing[:20]], "n_missing": len(missing),
                          "b_accepted": len(b_seq), "b_distinct": distinct, "b_increasing": increasing,
                          "ok": not missing and distinct and increasing}

        # C2: node 4 holds every learned A key and B's latest record.
        h4 = held_by[TARGET]
        if h4 is None:
            c2 = {"ok": False, "dump_missing": True}
        else:
            missing_a4 = sorted(k for k, ident in learned_a.items() if h4.get(k) != ident)
            b_ok = latest_b is None or h4.get(bm) == latest_b
            c2 = {"ok": not missing_a4 and b_ok, "missing_a_at_node4": missing_a4[:20],
                  "n_missing_a_at_node4": len(missing_a4),
                  "node4_b": list(h4[bm]) if bm in h4 else None,
                  "latest_b": list(latest_b) if latest_b else None}

        # C3: identical final records at every non-origin node, for every key.
        others = [n for n in NODES if n != o]
        if any(held_by[n] is None for n in others):
            c3 = {"ok": False, "dump_missing": [n for n in others if held_by[n] is None]}
        else:
            keys = set(learned_a) | ({bm} if learned_b else set())
            disagree = sorted(k for k in keys if len({held_by[n].get(k) for n in others}) != 1)
            c3 = {"ok": not disagree, "disagreeing_keys": disagree[:20], "n_disagreeing": len(disagree)}

        # C4: no conflict/invalid for any stream key of o, except the origin's
        # own rejections of its records returned in peers' snapshots (G9 D1).
        bad, self_invalid = [], 0
        for n in NODES:
            for e in events.get(n, []):
                if (e.get("event") == "apply" and e.get("mac") in keys_of[o]
                        and e.get("result") in ("ownership_conflict", "invalid")):
                    if e["result"] == "invalid" and n == o and e.get("origin_node_id") == o:
                        self_invalid += 1
                    else:
                        bad.append({"node": n, "mac": e["mac"], "result": e["result"],
                                    "origin": e.get("origin_node_id")})
        c4 = {"ok": not bad, "bad_results": bad[:20], "n_bad": len(bad),
              "self_origin_invalid_at_origin": self_invalid}

        b_at_4 = {_ident(e) for e in accepted(TARGET, o, {bm})}
        per_origin[str(o)] = {
            "pass": all(v["ok"] for v in c1.values()) and c2["ok"] and c3["ok"] and c4["ok"],
            "C1": c1, "C2": c2, "C3": c3, "C4": c4,
            "frames_sent": len(sent_o), "sent_a": len(sent_a), "sent_b": sent_b,
            "learned_a": len(learned_a), "learned_b": len(learned_b), "no_rule_host_port": no_rule_host,
            "generator_loss": (len(sent_a) - len(set(learned_a) & sent_a)) + (sent_b - len(learned_b)),
            "skipped_intermediate_b_at_node4": len(set(learned_b) - b_at_4),
        }

    # Catch-up per partition: node 4 holds every A key learned before the heal
    # and, per origin, a B record at least as new as the latest before it.
    acc4 = sorted((e for o in origins for e in accepted(TARGET, o)), key=lambda e: e["recorded_monotonic_s"])
    blocks, heals = marks.get("blocks", []), marks.get("heals", [])
    partitions = []
    for k, heal in enumerate(heals):
        heal_ns = heal * 1e9
        need_a = {e["mac"] for o in origins for e in learned_all[o][0]
                  if e["mac"] != b_mac(o) and e["learned_at_ns"] < heal_ns}
        need_b = {}
        for o in origins:
            before = [_ident(e) for e in learned_all[o][0] if e["mac"] == b_mac(o) and e["learned_at_ns"] < heal_ns]
            if before:
                need_b[b_mac(o)] = _ver(max(before, key=_ver))
        limit = blocks[k + 1] if k + 1 < len(blocks) else None
        have_a, have_b, catch = set(), {}, None

        def covered():
            return need_a <= have_a and all(m in have_b and have_b[m] >= v for m, v in need_b.items())

        for e in acc4:
            t = e["recorded_monotonic_s"]
            if limit is not None and t >= limit:
                break
            if e["mac"].startswith("02:b"):
                have_b[e["mac"]] = max(have_b.get(e["mac"], (-1, -1)), _ver(_ident(e)))
            else:
                have_a.add(e["mac"])
            if t >= heal and covered():
                catch = t - heal
                break
        if catch is None and covered():
            catch = 0.0
        block = blocks[k] if k < len(blocks) else None
        disc = [e["recorded_monotonic_s"] for n in (1, 2, 3) for e in events.get(n, [])
                if e.get("event") == "lifecycle" and e.get("name") == "disconnected"
                and block is not None and block < e["recorded_monotonic_s"] < heal]
        partitions.append({
            "block": block, "heal": heal,
            "catch_up_s": catch,
            "caught_up_before_next_block": (catch is not None) if limit is not None else None,
            "detection_s": (min(disc) - block) if disc else None,
        })

    # Final-state time (as analysis/g9_final_state_time.py): when node 4 first
    # applied the record it holds at the deadline, for every stream key it
    # should hold, minus the last heal.
    final_state_s = None
    h4 = held_by[TARGET]
    if h4 is not None and heals:
        want = {}
        for o in origins:
            _, la, lb = learned_all[o]
            want.update(la)
            if lb:
                want[b_mac(o)] = max(lb, key=_ver)
        if all(h4.get(k) == v for k, v in want.items()):
            reached = []
            for k, v in want.items():
                ts = [e["applied_at_ns"] for e in acc4 if e["mac"] == k and _ident(e) == v]
                if not ts:
                    reached = None
                    break
                reached.append(min(ts) / 1e9)
            if reached:
                final_state_s = max(reached) - heals[-1]

    reasons = {}
    for n in NODES:
        counts = {}
        for e in events.get(n, []):
            if e.get("event") == "lifecycle" and e.get("name") == "disconnect_reason":
                counts[str(e.get("detail"))] = counts.get(str(e.get("detail")), 0) + 1
        reasons[str(n)] = counts
    c2c3 = all(per_origin[str(o)]["C2"]["ok"] and per_origin[str(o)]["C3"]["ok"] for o in origins)
    return {
        "pass": all(per_origin[str(o)]["pass"] for o in origins),
        "C2_C3_all_origins": c2c3,
        "per_origin": per_origin,
        "partitions": partitions,
        "final_state_s": final_state_s,
        "disconnect_reasons_by_node": reasons,
        "dumps_ok": {str(n): held_by[n] is not None for n in NODES},
    }
