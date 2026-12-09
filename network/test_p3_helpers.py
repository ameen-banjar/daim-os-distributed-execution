"""Unit tests for the v1.5.0 (P3) helpers in daim_distributed_node.py that
need neither Os-Ken nor Mininet: the DAIM_ABLATION check and the canonical
table digest used by E2. Run: python3 -m unittest network/test_p3_helpers.py"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from daim_distributed_node import ABLATIONS, ablation_from_env, canonical_digest, p3_observe_from_env  # noqa: E402


def rec(mac, origin=2, epoch=1, seq=1, dpid=2, port=1, **extra):
    return {"mac": mac, "origin_node_id": origin, "owner_epoch": epoch, "sequence": seq,
            "owner_dpid": dpid, "owner_port": port, **extra}


class AblationTests(unittest.TestCase):
    def test_default_and_known(self):
        self.assertEqual(ablation_from_env({}), "none")
        self.assertEqual(ablation_from_env({"DAIM_ABLATION": ""}), "none")
        for name in ABLATIONS:
            self.assertEqual(ablation_from_env({"DAIM_ABLATION": name}), name)

    def test_unknown_refused(self):
        with self.assertRaises(ValueError):
            ablation_from_env({"DAIM_ABLATION": "no_snapshots"})

    def test_observe(self):
        self.assertFalse(p3_observe_from_env({}))
        self.assertTrue(p3_observe_from_env({"DAIM_P3_OBSERVE": "1"}))


class DigestTests(unittest.TestCase):
    def test_order_independent_and_ignores_timestamps(self):
        a = [rec("02:c0:00:01:00:00"), rec("02:c0:00:01:00:01", seq=2)]
        b = [dict(a[1], applied_at_ns=99, is_local=True), dict(a[0], learned_at_ns=7)]
        self.assertEqual(canonical_digest(a), canonical_digest(b))

    def test_every_identity_field_matters(self):
        base = [rec("02:c0:00:01:00:00")]
        d0 = canonical_digest(base)
        for field, value in (("mac", "02:c0:00:01:00:01"), ("origin_node_id", 3), ("owner_epoch", 2),
                             ("sequence", 2), ("owner_dpid", 3), ("owner_port", 2)):
            changed = [dict(base[0], **{field: value})]
            self.assertNotEqual(canonical_digest(changed), d0, field)

    def test_missing_or_extra_record_changes_digest(self):
        full = [rec("02:c0:00:01:00:%02x" % i) for i in range(4)]
        self.assertNotEqual(canonical_digest(full[:3]), canonical_digest(full))
        self.assertEqual(canonical_digest([]), canonical_digest([]))


if __name__ == "__main__":
    unittest.main()
