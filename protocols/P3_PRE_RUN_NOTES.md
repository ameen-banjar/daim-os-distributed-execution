# P3 pre-run notes (decisions fixed before the campaigns, 2026-12-09)

These notes accompany the frozen protocol `P3_STRENGTHENING_PROTOCOL.md` (commit 19064bd). They
record what the protocol left open and how the harness resolves it, plus what the smoke runs
showed. They were committed before the first campaign repetition. They do not change any
prediction, criterion or design cell of the protocol.

## D-P3-1. Seeds (the protocol says "fixed in the frozen protocol" but gives no value)

- Block-order seed for every shuffled campaign: **20261209** (the freeze date). Python
  `random.Random(f"20261209-<experiment>")`, one block = each condition once, 30 blocks.
- Bootstrap seed for every P3 confidence interval: **20261209** (2000 resamples).
- E0 reuses the v1.4.0 campaign scripts with their own seed (20260810), so its numbers are
  comparable with P2-1.

## D-P3-2. Run order inside each experiment

E3 runs in 30 shuffled blocks, as frozen. E1, E4 and E2 also run in 30 shuffled blocks (each
condition once per block), so slow drift on the VM cannot line up with one condition. E0 runs
the v1.4.0 scripts unchanged.

## D-P3-3. Observation mode

E1 (except its A1 G9 unit), E3 and E4 run with `DAIM_P3_OBSERVE=1`. It adds three event types
(`config`, `local_learn` with the identity of each local learn, `table_dump` on request) and
reads the state table without changing it. E0 runs with every v1.5.0 flag off.

## D-P3-4. E1 details

- G6K: h2 sends the frame from `K_p` right after G6's original ping, inside the partition. "Node 4
  holds `K_p`" is read from node 4's own table dump, taken as soon as node 4 logs an accepted record
  for `K_p`, or at the 15 s deadline if it never does.
- G8L: "the learn timestamps of the two claims" are the last local learns of the contested MAC at
  nodes 1 and 4 before the dump (a host may re-send from the contested MAC, and the last learn is
  the one last-writer-wins compares).
- A4 primary outcome ("at least one spurious `ownership_conflict` per repetition") is counted from
  the retained raw events of G1.

## D-P3-5. E2 details

- MAC encoding of pre-load key j of origin i: `02:c0:00:<i>:<j high byte>:<j low byte>`.
- Pre-load runs inside each node process before its switch connects and before any peer is dialed,
  through the learning app's NO_RULE path on the host port with a broadcast destination (so no
  flow is installed). Owner DPID is 0 (the learning app is initialized with DPID 0) and owner port
  is the host port (1); a two-node test on the Mac and the smoke runs confirmed that the node
  digests equal the independent reference digest.
- Host IPv6 is disabled right after the network starts in every E2 cell. In G7, 20 of 39,060
  snapshots carried one host record from host traffic; such a record would make "exactly the
  reference set" fail for a reason unrelated to the protocol.
- Per-entry `apply` events are switched off in every E2 cell, L = 0 included
  (`DAIM_SUPPRESS_APPLY_EVENTS=1`): at N = 32 and L = 3968 the per-entry output would be about two
  million JSON lines per bring-up. The L = 0 cells therefore differ from v1.4.0 G7 in two harness
  respects (no apply callback, IPv6 off); both are reported.
- Convergence uses each node's own `CLOCK_MONOTONIC` time of the count check (taken before the
  digest is computed); the harness-recorded time is kept too. Mesh-startup time is measured exactly
  as in G7 (harness polling of `snapshot_received`, 1 ms).

## D-P3-6. E3 details

- Final deadline = 15 s after the later of the last heal and the stream end (t = 31 s in every
  condition).
- netem is applied before the cluster starts, as in P1-1.
- "Updates the origin learned" are the origin's `local_learn` events on its host port (they carry the
  identity); its `no_rule` events on the host port are counted as well.
- Raw event logs are compressed after each repetition (an X5 log is about 20 MB).

## D-P3-7. E4 details

- Step 5 is a fixed 15 s wait. Smoke run 1 used an early exit "node 4 has re-synchronized with
  nodes 1, 2 and 3", which can never trigger: a peer that sent node 4 nothing during the block
  keeps its connection and does not re-synchronize. The peers node 4 did re-synchronize with are
  recorded.
- Infrastructure faults that may be retried are cluster bring-up failures only. A failure of the
  restarted node 2 to come up is part of the gate and is retained.

## Smoke runs (harness debugging only; retained under `results/network/distributed/p3/smoke/`, never pooled)

| Experiment | Smoke runs | Harness change after it |
|---|---|---|
| E0 | 1 (G1–G6 + G8 default invocation, G9) | none |
| E1 | 1 (A0, then one pass through A1–A4 and A1 G9) | none |
| E4 | 2 | after run 1: fixed 15 s wait (D-P3-7) |
| E3 | 1 (X1, X3, X5) | none |
| E2 | 1 (N/L = 4/0, 2/3968, 32/3968) | none |

Observations worth keeping for the paper (from smoke runs, not results):
- G6 reconvergence depends on whether the dialers' first reconnect SYN goes out before or after the
  firewall rule is removed; when it goes before, the SYN is dropped and the reconnect waits for the
  1 s SYN retransmission. One A0 smoke repetition showed 1.015 s. The E0 band applies to the median
  of 30.
- In E4 the killed node 2's kernel kept its orphaned connection to node 4 and, once the block was
  lifted, retransmitted the update the process had sent before it died; node 4 accepted it as a
  live update. The final records still follow the epoch rule.
