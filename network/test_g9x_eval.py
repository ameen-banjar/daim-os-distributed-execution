"""Unit tests for g9x_eval.py on a synthetic repetition (no VM needed).
Run: python3 -m unittest network/test_g9x_eval.py"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g9x_eval as ev  # noqa: E402

T0 = 100.0


def build(cond_name="X3"):
    """Origin 1 streams; node 4 is cut off during each partition and
    re-synchronizes by snapshot (A keys and B's latest only) 0.2 s after
    each heal. Nodes 2 and 3 receive everything live."""
    cond = ev.CONDITIONS[cond_name]
    rate = cond["rate"]
    o = 1
    events = {n: [] for n in ev.NODES}
    sent = {o: []}
    blocks = [T0 + b for b, _ in cond["partitions"]]
    heals = [T0 + h for _, h in cond["partitions"]]
    seq = 0
    for i in range(ev.n_frames(rate)):
        t = T0 + i / rate
        src = ev.frame_source(o, rate, i)
        sent[o].append({"i": i, "src": src, "t": t})
        seq += 1
        rec = {"mac": src, "origin_node_id": o, "owner_epoch": 1, "sequence": seq,
               "learned_at_ns": int(t * 1e9)}
        events[o].append({"event": "no_rule", "in_port": 1, "mac_src": src, "recorded_monotonic_s": t})
        events[o].append({"event": "local_learn", "in_port": 1, "recorded_monotonic_s": t, **rec})
        for n in (2, 3):
            events[n].append({"event": "apply", "result": "new" if src.startswith("02:a") or seq <= 2 else "updated",
                              "recorded_monotonic_s": t + 0.001, "applied_at_ns": int((t + 0.001) * 1e9), **rec})
        cut = any(b <= t < h for b, h in zip(blocks, heals))
        if not cut:
            events[4].append({"event": "apply", "result": "new", "recorded_monotonic_s": t + 0.001,
                              "applied_at_ns": int((t + 0.001) * 1e9), **rec})
    # snapshot after each heal: node 4 gets every A key learned so far and B's latest
    for h in heals:
        latest = {}
        for e in events[o]:
            if e["event"] == "local_learn" and e["learned_at_ns"] < h * 1e9:
                latest[e["mac"]] = e
        for mac, e in latest.items():
            rec = {k: e[k] for k in ("mac", "origin_node_id", "owner_epoch", "sequence", "learned_at_ns")}
            events[4].append({"event": "apply", "result": "updated", "recorded_monotonic_s": h + 0.2,
                              "applied_at_ns": int((h + 0.2) * 1e9), **rec})
        events[o].append({"event": "apply", "result": "invalid", "mac": ev.b_mac(o), "origin_node_id": o,
                          "recorded_monotonic_s": h + 0.2})
    for b in blocks:
        events[2].append({"event": "lifecycle", "name": "disconnected", "recorded_monotonic_s": b + 3.26})
    for n in ev.NODES:
        events[n].sort(key=lambda e: e["recorded_monotonic_s"])
    final = {}
    for e in events[o]:
        if e["event"] == "local_learn":
            final[e["mac"]] = {k: e[k] for k in ("mac", "origin_node_id", "owner_epoch", "sequence")}
    dumps = {n: list(final.values()) for n in ev.NODES}
    dumps[o] = [dict(d, is_local=True) for d in final.values()]
    marks = {"blocks": blocks, "heals": heals}
    return cond, events, sent, marks, dumps


class G9XEvalTests(unittest.TestCase):
    def test_clean_repetition_passes(self):
        cond, events, sent, marks, dumps = build("X3")
        r = ev.evaluate(cond, events, sent, marks, dumps, T0 + ev.STREAM_S)
        po = r["per_origin"]["1"]
        self.assertTrue(r["pass"], po)
        self.assertEqual(po["generator_loss"], 0)
        self.assertEqual(po["learned_a"], 160)
        self.assertEqual(po["C4"]["self_origin_invalid_at_origin"], 2)
        self.assertGreater(po["skipped_intermediate_b_at_node4"], 0)
        p1, p2 = r["partitions"]
        self.assertAlmostEqual(p1["catch_up_s"], 0.2, places=6)
        self.assertTrue(p1["caught_up_before_next_block"])
        self.assertIsNone(p2["caught_up_before_next_block"])
        self.assertAlmostEqual(p1["detection_s"], 3.26, places=6)
        self.assertIsNotNone(r["final_state_s"])

    def test_c2_fails_when_node4_misses_a_key(self):
        cond, events, sent, marks, dumps = build("X3")
        dumps[4] = dumps[4][1:]
        r = ev.evaluate(cond, events, sent, marks, dumps, T0 + ev.STREAM_S)
        po = r["per_origin"]["1"]
        self.assertFalse(po["C2"]["ok"])
        self.assertFalse(po["C3"]["ok"])  # node 4 now differs from nodes 2, 3
        self.assertFalse(r["pass"])

    def test_c2_fails_on_old_b(self):
        cond, events, sent, marks, dumps = build("X3")
        for d in dumps[4]:
            if d["mac"] == ev.b_mac(1):
                d["sequence"] -= 2
        r = ev.evaluate(cond, events, sent, marks, dumps, T0 + ev.STREAM_S)
        self.assertFalse(r["per_origin"]["1"]["C2"]["ok"])

    def test_c1_fails_on_missed_live_update(self):
        cond, events, sent, marks, dumps = build("X3")
        events[3] = [e for e in events[3] if not (e["event"] == "apply" and e["sequence"] == 7)]
        r = ev.evaluate(cond, events, sent, marks, dumps, T0 + ev.STREAM_S)
        self.assertFalse(r["per_origin"]["1"]["C1"]["3"]["ok"])
        self.assertTrue(r["per_origin"]["1"]["C1"]["2"]["ok"])

    def test_c4_conflict_counted(self):
        cond, events, sent, marks, dumps = build("X3")
        events[2].append({"event": "apply", "result": "ownership_conflict", "mac": ev.b_mac(1),
                          "origin_node_id": 3, "recorded_monotonic_s": T0 + 1})
        r = ev.evaluate(cond, events, sent, marks, dumps, T0 + ev.STREAM_S)
        self.assertFalse(r["per_origin"]["1"]["C4"]["ok"])

    def test_generator_loss(self):
        cond, events, sent, marks, dumps = build("X3")
        sent[1].append({"i": 999, "src": ev.b_mac(1), "t": T0 + 15.99})
        r = ev.evaluate(cond, events, sent, marks, dumps, T0 + ev.STREAM_S)
        self.assertEqual(r["per_origin"]["1"]["generator_loss"], 1)

    def test_missing_dump_fails(self):
        cond, events, sent, marks, dumps = build("X3")
        dumps[4] = None
        r = ev.evaluate(cond, events, sent, marks, dumps, T0 + ev.STREAM_S)
        self.assertFalse(r["per_origin"]["1"]["C2"]["ok"])
        self.assertIsNone(r["final_state_s"])

    def test_not_caught_up_between_partitions(self):
        cond, events, sent, marks, dumps = build("X3")
        h1, b2 = marks["heals"][0], marks["blocks"][1]
        events[4] = [e for e in events[4] if not (h1 <= e["recorded_monotonic_s"] < b2)]
        r = ev.evaluate(cond, events, sent, marks, dumps, T0 + ev.STREAM_S)
        self.assertFalse(r["partitions"][0]["caught_up_before_next_block"])
        self.assertIsNone(r["partitions"][0]["catch_up_s"])

    def test_conditions_and_macs(self):
        self.assertEqual(ev.n_frames(100.0), 1600)
        self.assertEqual(len(ev.a_macs(2, 100.0)), 800)
        self.assertEqual(ev.a_macs(3, 100.0)[-1], "02:a3:00:00:03:20")
        self.assertEqual(len(set(ev.a_macs(1, 100.0))), 800)
        self.assertEqual(ev.deadline_offset_s(ev.CONDITIONS["X1"]), 31.0)
        self.assertEqual(ev.deadline_offset_s(ev.CONDITIONS["X5"]), 31.0)


if __name__ == "__main__":
    unittest.main()
