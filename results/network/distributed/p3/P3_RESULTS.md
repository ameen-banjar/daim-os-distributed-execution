# P3 results: strengthening experiments E0–E4 (campaign of 2026-12-09)

Table numbers refer to the revised manuscript (2026-12-10): Table 7 is the G7 full-mesh startup
table (Table 6 before the revision), and the P3 results appear as Tables 6, 8, 11, and 12.

This note reports the P3 campaign against the frozen protocol (`P3_STRENGTHENING_PROTOCOL.md`,
commit 19064bd) and the pre-run notes (`P3_PRE_RUN_NOTES.md`, commit ff42a92). First, it states
the run itself. Then, it gives each experiment's predictions and outcomes in protocol order. Last,
it lists the failed predictions and the observations that the predictions did not cover. Failed
predictions are retained and will be reported in the paper.

## Run

- Campaign: `results/network/distributed/p3/campaign_20261209T142452Z` (artifact repository,
  branch `v1.5.0-dev`, commit recorded in `artifact_commit.txt`). E0's G9 part wrote its files to
  `results/network/distributed/g9/campaign_20261209T144237Z`, the default G9 location.
- VM `daim-lab-qemu`, kernel 6.8.0-142-generic, one timed cluster at a time, `nice 10`.
- Start 14:24:52 UTC, end 19:33:00 UTC (5 h 08 min). Order E0 → E1 → E4 → E3 → E2, as frozen.
- 900 repetitions in total: E0 60, and 840 for E1-E4 (E1 180, E4 60, E3 150, E2 450). E1 has six
  arms of 30, because A1 ran twice, once for G6K and once for G9 (corrected in v1.5.1; the first
  version of this note said "840 repetitions in total"). Every repetition exited with
  code 0. There were **no infrastructure faults and no retries**; the campaign holds no
  `infra_faults.jsonl`.
- Analysis scripts (artifact repository, `analysis/`): `g9_final_state_time.py` (existing),
  `p3_e1_ablation.py`, `p3_e4_restart.py`, `p3_e3_churn.py`, `p3_e2_scaling.py`. Bootstrap
  resamples: 2000, seed 20261209. The E2 table is in `analysis/p3/e2_table6.csv`.

## E0. Re-test on v1.5.0 (default behavior)

G1–G6 and G8 passed 30/30 each, and G9 passed 30/30. Every timing lies inside its band.

| Metric (median over 30) | v1.4.0 reference | Band | v1.5.0 | Verdict |
|---|---:|---|---:|---|
| G1 median of per-repetition medians | 0.173 ms | 0.143–0.203 ms | 0.167 ms | holds |
| G6 detection time | 3.290 s | 3.240–3.340 s | 3.289 s | holds |
| G6 reconvergence time | 0.180 s | 0.100–0.300 s | 0.204 s | holds |
| G9 catch-up time | 0.262 s | 0.130–0.400 s | 0.285 s | holds |
| G9 final-state time | 1.442 s | 1.392–1.492 s | 1.441 s (1.433–1.448) | holds |

G6 reconvergence is bimodal, as before. Ten of 30 repetitions took 0.97–1.02 s, and the other 20
took 0.10–0.22 s. The v1.4.0 netem campaign showed 13–14 such slow repetitions at d = 0. The
slow mode is the 1 s SYN retransmission recorded in pre-run note D-P3-4.

## E1. Ablation

| Variant | Primary outcome | Prediction | Result | Verdict |
|---|---|---|---:|---|
| A0 control | G6K key held at node 4 with the origin's identity | 30/30 | 30/30 | holds |
| A1 `no_snapshot` | G6K key absent at node 4 at the deadline | ≥ 27/30 | 30/30 | holds |
| A1 `no_snapshot` | G9 C2 fails (secondary) | 30/30 | 30/30 | holds |
| A2 `no_version_check` | G2, G3, G4 sequence differs from the expected one | 30/30 each | 30/30 each | holds |
| A3 `lww_conflict` | same owner at nodes 1–4 | ≥ 27/30 | 30/30 | holds |
| A3 `lww_conflict` | winner equals the later learner | ≥ 27/30 | 30/30 | holds |
| A4 `no_host_port_filter` | ≥ 1 spurious `ownership_conflict` per repetition | 30/30 | 30/30 | holds |

Hence, by the frozen rule, the snapshot exchange (A1), duplicate and stale rejection (A2), and the
host-port filter (A4) are each **necessary in the tested scenario**. A3's prediction concerned the
alternative policy and held (last-writer-wins made the nodes agree), so A3 shows a trade-off between
two conflict policies, not that conflict rejection is necessary. (Corrected 2026-12-10 after an
external review; the first version of this note said all four were necessary.)

Secondary outcomes:

- **A0.** G1, G6 and G8 passed 30/30. G8L found the owners split in every repetition: nodes 1–3
  hold origin 1 and node 4 holds itself (30/30). So the detect-only policy leaves the nodes
  disagreeing, as Section 8 of the manuscript states. No conflict appeared on any MAC other than
  the contested one.
- **A1.** Original G6 still passed in 4/30, through other live updates, as the protocol foresaw.
  G9 failed 30/30. Node 4 lacked 52–53 of the 80 A keys, and C3 failed too.
- **A2.** G2 and G3 gave `new, updated` instead of `new, duplicate` and `new, stale_rejected`.
  G4 gave `new, updated, updated` instead of `new, stale_rejected, updated`. This held in every
  repetition.
- **A3.** Every node took the later learner's claim. A node that received the winning claim second
  applied it as `updated`; a conflict was logged only where a losing claim arrived after the winner
  (21/30 repetitions, 34 events). The learn timestamps are CLOCK_MONOTONIC values, comparable only
  because all nodes run on one host. This is a trade-off: the nodes agree, but the policy picks by
  learn time and flags the conflict only sometimes. It is not a failure of either policy.
- **A4.** Spurious conflicts per repetition: 448–510. G1 still passed 30/30, so the pass/fail
  gate alone would not reveal this ablation.

## E4. Durable epoch and safe restart (G10)

The pre-check passed in 60/60 repetitions, so every repetition counts.

| Mode | Outcome | Prediction | Result | Verdict |
|---|---|---|---:|---|
| R0 | receivers 1 and 3 classify the post-restart update `stale_rejected` | 30/30 | 30/30 | holds |
| R0 | final record of X at receivers 1, 3 and 4 is the pre-restart record | 30/30 | **15/30** | **fails** |
| R1 | receivers 1 and 3 classify it `updated` | 30/30 | 30/30 | holds |
| R1 | final record at receivers 1, 3 and 4 is the post-restart record | 30/30 | 30/30 | holds |

The restarted origin held the post-restart record in 60/60, as predicted. The restarted node was
ready again 1.18 s after the kill in R0 and 1.09 s in R1 (medians). The pre-restart sequence of X
was 21, 22 or 23, not always 21. The node also learns from frames other than h2's 21 test frames
(for example the host's own MAC), so the harness reads the identity from node 2's log, as the
protocol requires.

**Why the R0 final-record prediction failed.** In all 15 failing repetitions, receivers 1 and 3
held the pre-restart record, but node 4 held the post-restart record. h2 sent X from the same port
before and after the restart, so both records name the same location; the post-restart record differs
only in its identity, which carries the same epoch and a lower sequence. Counted over all four nodes,
the restarted origin (which always held the post-restart record) disagreed with at least one receiver
in 30/30 R0 repetitions; among receivers 1, 3 and 4 alone, they disagreed in 15/30. In R1 all four
agreed in 30/30. (Node sets made explicit 2026-12-10 after an external review.)
The protocol assumed that, after the firewall rule is removed, node 4 resynchronizes with nodes 1
and 3, which hold the pre-restart record. However, the raw events show that this did not always
happen. Counting the snapshots node 4 received after X was first learned and before the deadline
dump:

| Mode | Node 4 resynchronized with | Repetitions | Final record at node 4 |
|---|---|---:|---|
| R0 | nodes 1 and 2 | 13 | pre-restart (correct) |
| R0 | node 2 only | 2 | pre-restart (correct) |
| R0 | node 2 only | 15 | **post-restart (disagrees with nodes 1 and 3)** |
| R1 | nodes 1 and 2 | 14 | post-restart (correct) |
| R1 | node 2 only | 16 | post-restart (correct) |

Node 4 never resynchronized with node 3 before the deadline, and with node 1 only in 27 of the 60
repetitions. A blocked connection is declared broken only when data is in flight on it and the 3 s
user timeout expires. Nodes do not relay another origin's updates, so the links from nodes 1
and 3 to node 4 often carried nothing during the block and stayed "connected". The restarted node
2, by contrast, always opened a fresh connection and sent a snapshot. Hence:

- In 13 R0 repetitions, node 1's snapshot delivered the pre-restart record, and node 4 then
  rejected the restarted origin's lower sequence.
- In 2 R0 repetitions, the pre-restart update reached node 4 from node 2's side, most likely
  through the killed process's orphaned socket, whose kernel kept retransmitting after the kill
  (the smoke-run observation in the pre-run notes).
- In the other 15, node 4 never saw the pre-restart update. It accepted the restarted origin's
  record as `new`, so it ended on the post-restart record, while nodes 1 and 3 kept the pre-restart
  record, which has the higher sequence.
  The nodes disagreed at the deadline. Nothing in v1.5.0 repairs this until some later reconnect.

**Origin 2's other pre-restart keys (added in v1.5.1).** The frozen predictions concern key X only.
Before the kill, h2 also sends 20 frames with distinct source MACs `02:d1:*`, which node 2 learns.
`analysis/p3_e4_key_count.py` counts, in each node's last table dump, the origin-2 records with
these MACs:

| Mode | Node 1 | Node 2 (restarted origin) | Node 3 | Node 4 |
|---|---|---|---|---|
| R0 | 20/20 in 30/30 | 0/20 in 30/30 | 20/20 in 30/30 | 20/20 in 15, **0/20 in 15** |
| R1 | 20/20 in 30/30 | 0/20 in 30/30 | 20/20 in 30/30 | 20/20 in 18, **0/20 in 12** |

So node 4 missed all 20 keys in 27 of the 60 repetitions, for the same reason as above: the idle
links from nodes 1 and 3 were never declared broken, so node 4 received no snapshot from them.
Moreover, the restarted origin held none of its own 20 earlier keys in 60/60. Its table is not
kept across a restart, and it rejects a record that names itself as origin (`invalid`), so the
copies that nodes 1 and 3 send back are not re-adopted. This is the designed behavior, not a
harness fault. It differs from OSPF, where a router that receives a newer copy of its own LSA
re-originates it (RFC 2328, Section 13.4). Thus, after a restart, the receivers can hold records
that their origin no longer has. The latest-state result of G6 and G9 holds for keys whose origin
stayed up and sent during the partition; it does not extend to this case.

So R0 shows a worse outcome than the frozen prediction expected. Without the epoch file, nodes 1
and 3 keep the older pre-restart record (30/30), as predicted. Also, a node that missed
the pre-restart update adopts the post-restart record, so the cluster disagrees about the key. With
the epoch file (R1), every receiver ends on the post-restart record in 30/30, whichever path
delivered it. The R1 claim therefore stands with the frozen scope: one process restart, with its
epoch storage intact.

## E3. Broadened churn (G9X)

| Condition | C1 | C2 | C3 | C4 | Prediction | Verdict |
|---|---:|---:|---:|---:|---|---|
| X1 (3 origins, 20/s, one partition) | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 each | holds |
| X2 (1 origin, 100/s, one partition) | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 each | holds |
| X3 (1 origin, 20/s, two partitions) | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 each | holds |
| X4 (1 origin, 20/s, netem 20 ms, 1%) | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 each | holds |
| X5 (3 origins, 100/s, two partitions, netem) | 30/30 | 30/30 | 30/30 | 30/30 | C2, C3 ≥ 27/30 | holds |

Reported metrics (medians over 30, with p95 and max; 95% CI of the median in brackets):

| Condition | Catch-up, partition 1 (s) | Catch-up, partition 2 (s) | Detection, partition 1 (s) | Skipped B at node 4 per origin |
|---|---|---|---|---:|
| X1 | 0.340 (0.429, 0.524) [0.308, 0.353] | – | 3.253 | 52 (51–54) |
| X2 | 0.425 (0.471, 0.517) [0.416, 0.437] | – | 3.369 | 270 (262–275) |
| X3 | 0.322 (0.348, 0.502) [0.306, 0.330] | 0.319 (0.349, 0.360) | 3.261 | 101 (100–106) |
| X4 | 0.708 (0.783, 0.788) [0.616, 0.738] | – | 3.523 | 55.5 (54–56) |
| X5 | 0.812 (1.343, 1.860) [0.787, 0.848] | 0.993 (1.208, 1.252) | 3.425 | 529 (510–579) |

- In X3 and X5, node 4 caught up between the two partitions in 30/30.
- Generator loss was 0 in every condition. Deferred-queue overflows were 0 in all 150
  repetitions, and so the connection aborts allowed by design never occurred. Every disconnect
  had reason code 4 (steady-state receive failure), the expected partition outcome.
- **Final-state time needs care.** It is measured from the last heal. In X1, X2 and X4 the stream
  runs until t = 16 s, 8 s after the heal, so the final record arrives about 7.95 s after the heal
  by construction. This is the end of the stream, not slow recovery. In X3 and X5 the last heal
  coincides with the end of the stream, so final-state time equals the second catch-up time.

## E2. Populated-state scaling (G7P)

All 450 bring-ups ran. In each of the 300 populated bring-ups (L = 512 and 3968), every node
completed with the reference digest, and the final re-check confirmed unchanged content.

| N | L = 0 mesh startup | L = 512 convergence | L = 3968 convergence | L = 3968 mesh startup | Snapshot data, L = 3968 |
|---:|---:|---:|---:|---:|---:|
| 2 | 6.7 ms | 8.1 ms [6.2, 9.2] | 17.8 ms [16.0, 20.1] | 18.4 ms | 3,968 entries, 0.35 MB |
| 4 | 11.4 ms | 10.8 ms [10.0, 11.5] | 28.2 ms [25.6, 31.7] | 31.5 ms | 16,147 entries, 1.44 MB |
| 8 | 12.4 ms | 17.6 ms [17.0, 19.5] | 80.0 ms [77.0, 82.4] | 93.0 ms | 79,086 entries, 7.0 MB |
| 16 | 27.3 ms | 59.0 ms [55.4, 62.7] | 311.6 ms [302.8, 332.9] | 375.7 ms | 408,594 entries, 36.4 MB |
| 32 | 104.4 ms | 253.8 ms [238.1, 273.6] | 1,472.3 ms [1,429.5, 1,545.2] | 1,633.1 ms | 2,038,328 entries, 181.5 MB |

Medians over 30 bring-ups; bootstrap 95% CI of the median in brackets. At N = 32 and L = 3968,
p95 is 2.36 s and max 2.80 s. Percentiles and intervals use the same functions as Table 7 (G7) of the
manuscript (`analysis/figure3_g7_scaling.py`), with seed 20261209. The full table, with p95 and max for every cell, is in
`analysis/p3/e2_table6.csv`.

| Prediction | Result | Verdict |
|---|---|---|
| P1: every node completes with a matching digest within 30 s, 300/300 | 300/300; slowest 2.80 s | holds |
| P2: at every N, median at L = 3968 > L = 512, and both > the L = 0 startup median | holds at N = 2, 8, 16, 32; at N = 4, L = 512 (10.8 ms) is **below** L = 0 (11.4 ms) | **fails at N = 4** |
| P3: no deferred-queue overflow or connection abort | 0 and 0 in all 450 | holds |

**On the P2 failure.** At N = 4 the two medians differ by 0.6 ms, and their confidence intervals
overlap ([10.0, 11.5] and [10.0, 11.7] ms). At this size, 512 records add less time than the
bring-up-to-bring-up variation. Also, the two quantities have different end points. Convergence
ends when the last node's record count reaches the total. Mesh startup ends with the last
`snapshot_received` event. A node can hold every record before its last snapshot exchange ends,
because each snapshot carries the sender's whole table, other origins' records included. Indeed,
convergence came before the same bring-up's mesh startup in 300/300 populated bring-ups. This
explains the result, but it does not change the verdict.

**Growth.** From N = 16 to 32 at L = 3968, the median grows 4.7-fold (311.6 to 1,472.3 ms). Snapshot
entries grow 5.0-fold, because each of the `N(N-1)` snapshot transfers carries up to the whole
table. So the growth tracks the data volume. Per-connection cost was not instrumented, so this
remains an explanation, not a verified cause.

## Failed predictions (to be reported in the paper)

1. **E4 R0, final record:** 15/30 instead of 30/30. Node 4 adopted the post-restart record, and so disagreed with nodes 1 and 3, in
   15 repetitions. In each of them, node 4 resynchronized only with the restarted origin before
   the deadline, because its idle links to nodes 1 and 3 had not been declared broken.
2. **E2 P2 at N = 4:** the L = 512 convergence median is 0.6 ms below the L = 0 startup median,
   inside overlapping confidence intervals.

## Observations not covered by the predictions

- **L = 0 startup is slower than Table 7.** E2's L = 0 cells re-measure mesh startup with the
  G7P harness. They give 104.4 ms at N = 32 (CI [97.5, 115.5] ms, against Table 7's 67.7 ms,
  CI [65.0, 70.2] ms) and 27.3 ms at N = 16 (CI [24.5, 28.9] ms, against 22.2 ms, CI [21.0, 23.1]
  ms). At N = 2–8 the confidence intervals overlap those of Table 7. The G7P harness differs
  from the G7 harness. It sets `DAIM_EXPECTED_TOTAL`, disables IPv6, suppresses apply events, runs
  a dump-request polling thread in every node, and ran under `nice 10`. This campaign cannot say
  which difference causes the gap. The paper should keep Table 7 as measured, give E2's L = 0 as
  its own reference, and compare populated convergence only against that reference.
- **Idle-link partitions can go undetected.** E4 shows that blocking a node's peer port need not
  break a connection that carries no data. So a node can stay "connected" through a partition and
  miss the reconnect snapshot from that peer. G6 and G9 detected their partitions because data was
  in flight. This limits the resynchronization claim, and Section 8 should state it.
- **Orphaned sockets can deliver a dead process's last update.** After `kill -9`, node 4 received
  the pre-restart record from node 2's side in 3 R0 and 6 R1 repetitions, most likely through
  the kernel retransmitting the killed process's queued data. This is kernel behavior, not part of
  the protocol.
