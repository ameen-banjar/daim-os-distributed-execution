"""One DAIM distributed node: a real OpenFlow 1.3 controller process for
exactly one switch, backed by daim_distributed_learning_app (libdaim_
distributed.so) instead of the single-Core daim_learning_app used by Paper
1's daim_bridge_controller.py. Each node is its own OS process with its own
memory -- see daim_distributed_learning_app.h and daim_peer_transport.h for
why that gives real isolation without touching daim_core.c.

Configuration is via environment variables (not argv, which osken-manager
itself parses), matching daim_bridge_controller.py's convention:

  DAIM_NODE_ID            This node's ID (uint64), used as origin_node_id
                           for everything it learns locally.
  DAIM_OWNER_EPOCH         This node's epoch for this run (see daim_
                           distributed_state.h's fencing-assumption note:
                           operator-supplied, e.g. the current unix time,
                           not a self-managed durable counter).
  DAIM_CHAIN_ORDER         Comma-separated node IDs in this run's linear
                           topology order, e.g. "1,2,3,4".
  DAIM_PORT_TOWARD_LOWER   OVS port number facing the lower-indexed
                           neighbour in DAIM_CHAIN_ORDER.
  DAIM_PORT_TOWARD_HIGHER  OVS port number facing the higher-indexed
                           neighbour.
  DAIM_PEER_LISTEN_PORT    TCP port this node's peer transport listens on.
  DAIM_PEER_ADDRS          Comma-separated host:port peers to dial (may be
                           empty for a single-node run).

v1.5.0 additions (P3 protocol); every one is off by default, so an unset
environment gives exactly the v1.4.0 behavior and event stream:

  DAIM_ABLATION            One of none (default), no_snapshot,
                           no_version_check, lww_conflict,
                           no_host_port_filter (read by the C modules; see
                           daim_ablation.h). An unknown value is refused
                           here at start-up instead of silently running the
                           control.
  DAIM_EPOCH_FILE          Optional durable owner epoch (P3 E4). When set,
                           the epoch is stored + 1 from this file, written
                           back with fsync before the node learns or dials
                           (daim_epoch_store.h), and DAIM_OWNER_EPOCH is
                           ignored. Any storage failure raises
                           EpochStoreError: the node refuses to start.
  DAIM_EXPECTED_TOTAL      P3 E2: the reference record total. After every
                           imported snapshot the node compares its record
                           count with it; the first time they are equal it
                           emits "table_complete" with its canonical digest
                           (daim_host_count, canonical_digest). Unset or 0:
                           off.
  DAIM_SUPPRESS_APPLY_EVENTS  P3 E2: "1" registers no per-entry apply
                           callback, so no "apply" event is written (the
                           transport skips a NULL callback). Used only for
                           populated-state scaling, where per-entry JSON
                           output would dominate the measured time.
  DAIM_P3_OBSERVE          "1" adds observation-only events: "config" at
                           start, "local_learn" with the identity (origin,
                           epoch, sequence) of every local learn, and
                           "table_dump" on request (see DAIM_DUMP_REQUEST_
                           FILE in daim_distributed_controller.py). These
                           read the state table; they never change it.

This module is deliberately Os-Ken-free (no OpenFlow/Mininet dependency),
so it can be imported and its transport/ctypes layer exercised directly
(e.g. against daim_synthetic_peer.py) without Os-Ken installed. See
daim_distributed_controller.py for the Os-Ken app that wires this into a
real Packet-In path, and its docstring for the environment-variable
configuration.

Emits JSONL events to stdout via emit(): "apply" for every daim_host_apply_
remote/snapshot-entry result (from the transport's on_apply callback);
"lifecycle" for connection events. daim_distributed_controller.py adds
"ready" and "no_rule" on top of these.
"""
import ctypes
import hashlib
import json
import os
import pathlib
import subprocess
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
LIB_PATH = ROOT / "implementation" / "build" / "libdaim_distributed.so"
MAC_ADDR_LEN = 6
PORT_FLOOD = 0xFFFB
PORT_NONE = 0xFFFE

APPLY_RESULT_NAMES = ["new", "updated", "duplicate", "stale_rejected", "ownership_conflict", "invalid"]
ABLATIONS = ("none", "no_snapshot", "no_version_check", "lww_conflict", "no_host_port_filter")


def ablation_from_env(environ=None):
    """The DAIM_ABLATION value, normalized; raises ValueError on an unknown
    one (the C parser would silently treat it as "none")."""
    value = (os.environ if environ is None else environ).get("DAIM_ABLATION", "") or "none"
    if value not in ABLATIONS:
        raise ValueError(f"unknown DAIM_ABLATION={value!r}; expected one of {ABLATIONS}")
    return value


class EpochStoreError(RuntimeError):
    """The durable epoch could not be read, parsed or stored; the node must
    not start (never fall back to a default epoch)."""


def p3_observe_from_env(environ=None):
    return (os.environ if environ is None else environ).get("DAIM_P3_OBSERVE", "") == "1"


def canonical_entry(entry):
    """One record's identity and content, as the P3 E2 digest uses it."""
    return (entry["mac"], int(entry["origin_node_id"]), int(entry["owner_epoch"]),
            int(entry["sequence"]), int(entry["owner_dpid"]), int(entry["owner_port"]))


def canonical_digest(entries):
    """SHA-256 over the sorted canonical records, one line each:
    mac,origin,epoch,sequence,owner_dpid,owner_port. Order-independent, so a
    node's table and an independently computed reference set compare equal
    exactly when they hold the same records."""
    lines = sorted("%s,%d,%d,%d,%d,%d" % canonical_entry(e) for e in entries)
    return hashlib.sha256("".join(line + "\n" for line in lines).encode("ascii")).hexdigest()

# Under Os-Ken, eventlet.monkey_patch(thread=True) (os_ken/lib/hub.py) makes
# threading.Lock a greenlet-cooperative lock, not a real OS mutex. emit() is
# called both from the main eventlet-managed greenlet (via daim_distributed_
# controller.py) and directly from the C transport's own native pthreads
# (_on_apply/_on_lifecycle below, invoked by fire_lifecycle/on_apply in
# daim_peer_transport.c) -- a foreign OS thread acquiring a green lock is
# unsafe (confirmed via strace/gdb: it lands in greenlet's g_switch/
# inner_bootstrap machinery and can stall indefinitely, worse as peer count
# grows). eventlet.patcher.original("threading") -- the same idiom os_ken/
# lib/hub.py itself uses for a related reason -- returns the true pre-patch
# module, giving a real mutex safe for both callers. Falls back to plain
# threading.Lock() when eventlet isn't installed, per this module's own
# no-Os-Ken-required design (see module docstring).
try:
    import eventlet.patcher
    _real_threading = eventlet.patcher.original("threading")
except ImportError:
    _real_threading = threading
_print_lock = _real_threading.Lock()


def emit(event, **fields):
    with _print_lock:
        print(json.dumps({"event": event, **fields}), flush=True)


def mac_bytes_to_str(mac_bytes):
    return ":".join("%02x" % b for b in mac_bytes)


def mac_str_to_bytes(mac):
    return [int(part, 16) for part in mac.split(":")]


def run_ovs_command(argv):
    args = [a.decode() if isinstance(a, bytes) else a for a in argv]
    result = subprocess.run(args, capture_output=True, text=True)
    return result.returncode


class HostLocation(ctypes.Structure):
    """Mirrors struct daim_host_location (daim_distributed_state.h)."""
    _fields_ = [
        ("mac", ctypes.c_uint8 * MAC_ADDR_LEN),
        ("origin_node_id", ctypes.c_uint64),
        ("owner_dpid", ctypes.c_uint64),
        ("owner_port", ctypes.c_uint32),
        ("owner_epoch", ctypes.c_uint64),
        ("sequence", ctypes.c_uint64),
        ("is_local", ctypes.c_uint8),
        ("learned_at_ns", ctypes.c_uint64),
        ("applied_at_ns", ctypes.c_uint64),
    ]

    def to_dict(self):
        return {
            "mac": mac_bytes_to_str(bytes(self.mac)),
            "origin_node_id": self.origin_node_id,
            "owner_dpid": self.owner_dpid,
            "owner_port": self.owner_port,
            "owner_epoch": self.owner_epoch,
            "sequence": self.sequence,
            "is_local": bool(self.is_local),
            "learned_at_ns": self.learned_at_ns,
            "applied_at_ns": self.applied_at_ns,
        }


class NoRulePacketInfo(ctypes.Structure):
    """Mirrors struct no_rule_packet_info (daim_os_api.h); same layout
    daim_core_bridge.py uses for the Paper 1 bridge."""
    _pack_ = 1
    _fields_ = [
        ("in_port", ctypes.c_uint16),
        ("mac_src", ctypes.c_uint8 * MAC_ADDR_LEN),
        ("mac_dst", ctypes.c_uint8 * MAC_ADDR_LEN),
        ("ethernet_type", ctypes.c_uint16),
        ("ip_source", ctypes.c_uint32),
        ("ip_destination", ctypes.c_uint32),
        ("ip_netmask_source", ctypes.c_uint8),
        ("ip_netmask_destination", ctypes.c_uint8),
        ("ip_port_source", ctypes.c_uint16),
        ("tp_port_destination", ctypes.c_uint16),
        ("ip_proto", ctypes.c_uint8),
        ("vlan_id", ctypes.c_uint16),
        ("vlan_pcp", ctypes.c_uint8),
        ("ip_tos", ctypes.c_uint8),
    ]


class SwitchAdapterOps(ctypes.Structure):
    _fields_ = [
        ("port_read", ctypes.c_void_p),
        ("port_write", ctypes.c_void_p),
        ("switch_ioctl", ctypes.c_void_p),
        ("flow_add", ctypes.c_void_p),
        ("flow_delete", ctypes.c_void_p),
        ("destroy", ctypes.c_void_p),
    ]


class SwitchAdapter(ctypes.Structure):
    _fields_ = [
        ("ops", ctypes.POINTER(SwitchAdapterOps)),
        ("context", ctypes.c_void_p),
    ]


EXECUTOR_CFUNC = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_char_p))
APPLY_EVENT_CFUNC = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_uint64, ctypes.POINTER(HostLocation), ctypes.c_int
)
LIFECYCLE_EVENT_CFUNC = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint64, ctypes.c_uint64
)
SNAPSHOT_EMIT_CFUNC = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(HostLocation))


class TransportStats(ctypes.Structure):
    """Mirrors struct daim_peer_transport_stats (daim_peer_transport.h)."""
    _fields_ = [(name, ctypes.c_uint64) for name in (
        "active_connections", "configured_peers", "messages_sent", "bytes_sent",
        "messages_received", "bytes_received", "reconnect_attempts",
        "snapshot_entries_sent", "snapshot_entries_received",
        "deferred_updates_replayed", "deferred_updates_overflow_forced_reconnects")]


def preload_mac(node_id, j):
    """P3 E2 pre-load key j (1-based) of origin node_id: 02:c0:00:<i>:<j>."""
    return [0x02, 0xC0, 0x00, node_id, (j >> 8) & 0xFF, j & 0xFF]


class TransportCallbacks(ctypes.Structure):
    _fields_ = [
        ("on_apply", APPLY_EVENT_CFUNC),
        ("on_lifecycle", LIFECYCLE_EVENT_CFUNC),
        ("context", ctypes.c_void_p),
    ]


HOST_PORT = 1  # every switch in the gate topology has its own host on port 1


class DistributedNode:
    def __init__(self, node_id, owner_epoch, chain_order, port_toward_lower, port_toward_higher,
                 peer_listen_port, host_port=HOST_PORT):
        if not LIB_PATH.exists():
            raise FileNotFoundError(f"{LIB_PATH} not found; run `make all` in implementation/ first")
        self.node_id = node_id
        self.ablation = ablation_from_env()
        self.observe = p3_observe_from_env()
        self._last_local_identity = {}
        self.epoch_file = os.environ.get("DAIM_EPOCH_FILE") or None
        self.host_port = host_port
        self.expected_total = int(os.environ.get("DAIM_EXPECTED_TOTAL", "0") or 0)
        self._complete_lock = _real_threading.Lock()
        self._complete_checked = False
        self.lib = ctypes.CDLL(str(LIB_PATH))
        self._configure_signatures()

        # Durable epoch first: before the state table, the transport (which
        # dials peers) or the learning app (which learns) exist.
        if self.epoch_file:
            stored = ctypes.c_uint64(0)
            if self.lib.daim_epoch_store_advance(self.epoch_file.encode(), ctypes.byref(stored)) != 0:
                emit("epoch_store_error", node_id=node_id, epoch_file=self.epoch_file)
                raise EpochStoreError(f"cannot advance durable epoch in {self.epoch_file}")
            owner_epoch = stored.value
            emit("epoch_store", node_id=node_id, epoch_file=self.epoch_file, owner_epoch=owner_epoch)
        self.owner_epoch = owner_epoch

        if self.lib.daim_host_state_init(ctypes.c_uint64(node_id), ctypes.c_uint64(owner_epoch)) != 0:
            raise RuntimeError("daim_host_state_init failed")

        # daim_distributed_learning_app_init only registers this process's
        # NO_RULE handler (daim_signal) -- it does not itself bring up DAIM
        # Core, exactly like Paper 1's daim_learning_app_init(). Paper 1's
        # daim_core_bridge.py calls daim_init() before daim_learning_app_
        # init() for this reason; this had been missed here, so daim_core_
        # emit(NO_RULE, ...) was silently a no-op -- on_no_rule never ran,
        # so no local learn or dissemination ever happened, while G2-G4
        # still passed because the synthetic peer drives daim_host_apply_
        # remote directly and never goes through this path. Confirmed via
        # a local two-node repro before this fix (decided_port was always
        # its zero-initialised default, never PORT_FLOOD or a real port).
        if self.lib.daim_init() != 0:
            raise RuntimeError("daim_init failed")

        self._on_apply_cb = APPLY_EVENT_CFUNC(self._on_apply)
        self._on_lifecycle_cb = LIFECYCLE_EVENT_CFUNC(self._on_lifecycle)
        suppress_apply = os.environ.get("DAIM_SUPPRESS_APPLY_EVENTS", "") == "1"
        callbacks = TransportCallbacks(APPLY_EVENT_CFUNC() if suppress_apply else self._on_apply_cb,
                                       self._on_lifecycle_cb, None)
        self.transport = self.lib.daim_peer_transport_create(
            ctypes.c_uint64(node_id), ctypes.c_uint64(owner_epoch), ctypes.c_int(peer_listen_port),
            ctypes.byref(callbacks),
        )
        if not self.transport:
            raise RuntimeError(f"daim_peer_transport_create failed (port={peer_listen_port})")
        self._callbacks_keepalive = callbacks  # ctypes does not keep this alive on its own

        self.executor_cb = EXECUTOR_CFUNC(self._executor)
        self.adapter = SwitchAdapter()
        if self.lib.daim_ovs_adapter_create(ctypes.byref(self.adapter), self.executor_cb, None) != 0:
            raise RuntimeError("daim_ovs_adapter_create failed")

        chain_array = (ctypes.c_uint64 * len(chain_order))(*chain_order)
        rc = self.lib.daim_distributed_learning_app_init(
            ctypes.byref(self.adapter), ctypes.c_uint64(node_id), ctypes.c_uint64(0),  # dpid set later
            ctypes.c_uint16(host_port),
            chain_array, ctypes.c_size_t(len(chain_order)),
            ctypes.c_uint16(port_toward_lower), ctypes.c_uint16(port_toward_higher),
            self.transport,
        )
        if rc != 0:
            raise RuntimeError("daim_distributed_learning_app_init failed")
        if self.observe:
            emit("config", node_id=node_id, owner_epoch=owner_epoch, ablation=self.ablation)

    def _configure_signatures(self):
        self.lib.daim_init.restype = ctypes.c_uint16
        self.lib.daim_epoch_store_advance.restype = ctypes.c_int
        self.lib.daim_epoch_store_advance.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint64)]
        self.lib.daim_host_state_init.restype = ctypes.c_int
        self.lib.daim_host_state_init.argtypes = [ctypes.c_uint64, ctypes.c_uint64]

        self.lib.daim_peer_transport_create.restype = ctypes.c_void_p
        self.lib.daim_peer_transport_create.argtypes = [
            ctypes.c_uint64, ctypes.c_uint64, ctypes.c_int, ctypes.POINTER(TransportCallbacks),
        ]
        self.lib.daim_peer_transport_add_peer.restype = ctypes.c_int
        self.lib.daim_peer_transport_add_peer.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        self.lib.daim_peer_transport_destroy.argtypes = [ctypes.c_void_p]

        self.lib.daim_ovs_adapter_create.restype = ctypes.c_int
        self.lib.daim_ovs_adapter_create.argtypes = [
            ctypes.POINTER(SwitchAdapter), EXECUTOR_CFUNC, ctypes.c_void_p,
        ]

        self.lib.daim_distributed_learning_app_init.restype = ctypes.c_int
        self.lib.daim_distributed_learning_app_init.argtypes = [
            ctypes.POINTER(SwitchAdapter), ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint16,
            ctypes.POINTER(ctypes.c_uint64), ctypes.c_size_t,
            ctypes.c_uint16, ctypes.c_uint16, ctypes.c_void_p,
        ]
        self.lib.daim_host_lookup.restype = ctypes.c_int
        self.lib.daim_host_lookup.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.POINTER(HostLocation)]
        self.lib.daim_host_count.restype = ctypes.c_size_t
        self.lib.daim_host_count.argtypes = []
        self.lib.daim_peer_transport_get_stats.restype = None
        self.lib.daim_peer_transport_get_stats.argtypes = [ctypes.c_void_p, ctypes.POINTER(TransportStats)]
        self.lib.daim_host_export_snapshot.restype = ctypes.c_int
        self.lib.daim_host_export_snapshot.argtypes = [SNAPSHOT_EMIT_CFUNC, ctypes.c_void_p]
        self.lib.daim_distributed_learning_app_packet_in.restype = ctypes.c_uint16
        self.lib.daim_distributed_learning_app_packet_in.argtypes = [
            ctypes.c_char_p, ctypes.POINTER(NoRulePacketInfo),
        ]

    def _executor(self, _context, argv):
        args = []
        i = 0
        while argv[i] is not None:
            args.append(argv[i])
            i += 1
        return run_ovs_command(args)

    def _on_apply(self, _context, from_peer_node_id, loc_ptr, result):
        # loc.applied_at_ns is stamped by the C transport layer right before
        # this callback fires (daim_peer_transport.c), with this node's own
        # monotonic_ns() at receive time -- not carried over from the wire,
        # where it would equal the origin's own learned_at_ns for a fresh
        # local learn and make propagation latency always exactly zero.
        loc = loc_ptr.contents
        emit("apply", from_peer_node_id=from_peer_node_id,
             result=APPLY_RESULT_NAMES[result], **loc.to_dict())

    def _on_lifecycle(self, _context, event_name, peer_node_id, detail):
        name = event_name.decode()
        emit("lifecycle", name=name, peer_node_id=peer_node_id, detail=detail)
        if self.expected_total and name == "snapshot_received":
            self._check_complete()

    def _check_complete(self):
        # P3 E2: once, the first time the record count equals the reference
        # total after an imported snapshot. The count is taken first and
        # timed; the digest (over a copy of the table) is computed after.
        with self._complete_lock:
            if self._complete_checked:
                return
            count = self.lib.daim_host_count()
            if count != self.expected_total:
                return
            t_count = time.monotonic()
            self._complete_checked = True
        entries = self.export_table()
        emit("table_complete", count=len(entries), expected_total=self.expected_total,
             digest=canonical_digest(entries), t_count_monotonic=t_count, t_emit_monotonic=time.monotonic())

    def record_count(self):
        return self.lib.daim_host_count()

    def transport_stats(self):
        st = TransportStats()
        self.lib.daim_peer_transport_get_stats(self.transport, ctypes.byref(st))
        return {name: getattr(st, name) for name, _ in TransportStats._fields_}

    def preload(self, k):
        """P3 E2: learn k synthetic local records through the normal local-
        learn path (the learning app's Packet-In -> NO_RULE handler, on the
        host port, destination broadcast so no flow is installed), in the
        fixed order j = 1..k. Called before the switch connects and before
        any peer is dialed, so the records get sequences 1..k. Returns the
        record count afterwards."""
        info = NoRulePacketInfo()
        info.in_port = self.host_port
        info.mac_dst = (ctypes.c_uint8 * MAC_ADDR_LEN)(*([0xFF] * MAC_ADDR_LEN))
        for j in range(1, k + 1):
            info.mac_src = (ctypes.c_uint8 * MAC_ADDR_LEN)(*preload_mac(self.node_id, j))
            self.lib.daim_distributed_learning_app_packet_in(b"preload", ctypes.byref(info))
        return self.record_count()

    def add_peer(self, host, port):
        if self.lib.daim_peer_transport_add_peer(self.transport, host.encode("ascii"), port) != 0:
            raise RuntimeError(f"daim_peer_transport_add_peer failed for {host}:{port}")

    def packet_in(self, bridge, in_port, mac_src, mac_dst, ethernet_type=0):
        info = NoRulePacketInfo()
        info.in_port = in_port
        info.mac_src = (ctypes.c_uint8 * MAC_ADDR_LEN)(*mac_src)
        info.mac_dst = (ctypes.c_uint8 * MAC_ADDR_LEN)(*mac_dst)
        info.ethernet_type = ethernet_type
        out_port = self.lib.daim_distributed_learning_app_packet_in(bridge.encode("ascii"), ctypes.byref(info))
        if self.observe:
            self._emit_local_learn(mac_src, in_port)
        return out_port

    def lookup(self, mac):
        """The held record for `mac` (list of 6 ints) as a dict, or None."""
        loc = HostLocation()
        mac_arr = (ctypes.c_uint8 * MAC_ADDR_LEN)(*mac)
        if self.lib.daim_host_lookup(mac_arr, ctypes.byref(loc)) != 1:
            return None
        return loc.to_dict()

    def _emit_local_learn(self, mac_src, in_port):
        # Observation only (DAIM_P3_OBSERVE=1): if this Packet-In left a
        # locally owned record with a new identity, log that identity. A
        # Packet-In that did not learn (transit port, A4 off) leaves the
        # identity unchanged and logs nothing.
        rec = self.lookup(mac_src)
        if not rec or not rec["is_local"] or rec["origin_node_id"] != self.node_id:
            return
        identity = (rec["owner_epoch"], rec["sequence"])
        if self._last_local_identity.get(rec["mac"]) == identity:
            return
        self._last_local_identity[rec["mac"]] = identity
        emit("local_learn", in_port=in_port, **rec)

    def export_table(self):
        """Every held record, as dicts (a copy taken under the table lock)."""
        entries = []

        def _collect(_context, loc_ptr):
            entries.append(loc_ptr.contents.to_dict())

        cb = SNAPSHOT_EMIT_CFUNC(_collect)
        if self.lib.daim_host_export_snapshot(cb, None) < 0:
            raise RuntimeError("daim_host_export_snapshot failed")
        return entries

    def dump_table(self, token, include_entries_up_to=None):
        """Emit one "table_dump" event: record count, canonical digest, and
        the records themselves when there are at most include_entries_up_to
        of them or the token ends in ":full" (large populated tables
        otherwise log only count and digest)."""
        if include_entries_up_to is None:
            include_entries_up_to = int(os.environ.get("DAIM_DUMP_MAX_ENTRIES", "256"))
        entries = self.export_table()
        fields = {"token": token, "count": len(entries), "digest": canonical_digest(entries),
                  "transport_stats": self.transport_stats()}
        if len(entries) <= include_entries_up_to or token.endswith(":full"):
            fields["entries"] = entries
        emit("table_dump", **fields)

