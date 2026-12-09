# P3: DAIM-02 strengthening experiments E0–E4 (frozen protocol, 2026-12-09)

Status: **frozen.** Approved by the author on 2026-12-09 (v1 in principle with requested revisions,
v2 final). This file's git commit is the freeze point. It was committed before any harness code
for E0–E4 was written or run. Implementation must follow it; deviations are recorded in the
results notes (`P3_*_RESULTS.md`), never by editing this file. Failed predictions are reported.

| Objection a JNCA reviewer is likely to raise | Experiment |
|---|---|
| "The baselines show the mechanism exists, not that each part is needed." | E1, ablation |
| "67.7 ms is mesh startup; when do 32 nodes hold the same correct populated state?" | E2, populated-state scaling (**highest value**) |
| "G9 is one origin, one rate, one partition, no impairment." | E3, broadened churn |
| "A restarted node can accept stale state; the paper only discloses it." | E4, durable epoch and restart |

## Common rules (all experiments)

- Environment as in the paper: Lima QEMU VM `daim-lab-qemu` (Ubuntu 24.04 ARM64, 6 vCPU,
  10 GiB), OVS 3.3.4, Mininet 2.3.0, Os-Ken 2.6.0, Python 3.12.3; kernel recorded per run.
- **One timed cluster active at a time on the VM.** `nice`, per-repetition evidence files
  (checkpoints), so an interrupted campaign resumes without loss. Never more than 3 parallel
  workers on the Mac.
- New code goes in as artifact **v1.5.0**. Every new behavior is behind an environment variable
  whose default is the v1.4.0 behavior.
- Fresh Mininet cluster per repetition, full teardown after. 30 repetitions per condition.
  Statistics: median, p95, max, bootstrap 95% CI on the median (2000 resamples; the seed of each
  campaign is fixed in its frozen protocol).
- Up to 3 smoke runs per experiment to debug the harness only; retained, labeled, never pooled.
- No repetition is re-run because of its result. A repetition lost to an infrastructure fault
  (VM crash, Mininet start failure before the gate starts) is retried, and the faults are reported
  with their count. A repetition that times out inside the gate is **not** an infrastructure fault:
  it is retained and reported.
- Failed predictions are reported in the paper. Release of v1.5.0 on GitHub and Zenodo is a
  separate decision that needs the author's approval.

## E0. Re-test of the listed gates on v1.5.0 (default behavior)

Scope: G1–G6 and G8 (30 repetitions) and G9 (30 repetitions) on v1.5.0 with every new flag off.
The netem campaign and G7 are not part of E0 (G7 at L = 0 is re-measured inside E2).

**Predictions.** Every gate passes 30/30, and each timing metric lies inside a fixed tolerance
band around its v1.4.0 reference value (Tables 3 and 4 of the manuscript):

| Metric (v1.5.0 median over the 30 repetitions) | v1.4.0 reference | Tolerance band |
|---|---:|---|
| G1 median of per-repetition medians | 0.173 ms | 0.143–0.203 ms (±0.030 ms) |
| G6 detection time | 3.290 s | 3.240–3.340 s (±0.050 s) |
| G6 reconvergence time | 0.180 s | 0.100–0.300 s |
| G9 catch-up time | 0.262 s | 0.130–0.400 s |
| G9 final-state time | 1.442 s | 1.392–1.492 s (±0.050 s) |

A value outside its band is reported as a failed prediction, with both numbers. Passing gates and
timings inside the bands support stability of the **tested** behavior across the two versions.
They do not establish that the versions are equivalent under all conditions.

## E1. Ablation: is each mechanism necessary?

One flag `DAIM_ABLATION` selects one variant; the default is no ablation (A0).

| Variant | What is switched off | Runs (30 each) | Primary outcome and prediction | Secondary (reported) |
|---|---|---|---|---|
| A0 | nothing (control) | G6K, G8L, G1 (this campaign; G2–G4, G9 from E0) | G6K: named key present at node 4 in 30/30 | all gates pass |
| A1 `no_snapshot` | snapshot exchange on connect and reconnect (both sides send an empty snapshot and import nothing) | G6K, G9 | G6K: named key **absent** at node 4 at the deadline in ≥ 27/30 | G6 pass/fail; G9 C2 (predicted to fail in 30/30) |
| A2 `no_version_check` | duplicate/stale rejection: a same-origin update is always applied | G2, G3, G4, G9 | G2, G3, G4: classification sequence differs from the expected one in 30/30 each | G9 outcome, no prediction |
| A3 `lww_conflict` | conflict rejection replaced by last-writer-wins on the origin's learn timestamp (ties: higher origin id) | G8L | owner agreement across nodes 1–4: same owner at all four in ≥ 27/30; the winner equals the later learner in ≥ 27/30 | G8's original criteria are not used as evidence here, because "reject the conflict" fails by construction once the policy changes |
| A4 `no_host_port_filter` | the rule that learns a source only on the node's own host port | G1 | at least one spurious `ownership_conflict` in every repetition (30/30) | G1 pass/fail |

**G6K (named-key variant of G6).** Same partition as G6 (node 4's peer port blocked; node 4 never
dials). During the partition, h2 sends **one** frame from a fresh synthetic source MAC
`K_p = 02:e0:00:00:00:01`, so origin 2 learns `K_p` once, with an identity `(2, e, s)` taken from
origin 2's own log. `K_p` is never sent again, so after healing it can reach node 4 only through a
reconnect snapshot. The original G6 traffic and measurements run unchanged around it. **Outcome:**
whether node 4 holds `K_p` with exactly that identity within 15 s after the firewall rule is removed.
The original G6 result is kept as a secondary outcome, because G6 can pass through some other live
update from the origin.

**G8L (G8 with agreement metrics).** G8 unchanged, plus, 10 s after the second claim, the owner of
the contested MAC recorded at each of nodes 1–4 and the learn timestamps of the two claims. The
same metrics are recorded in A0 for comparison (A0 may leave nodes disagreeing; Section 8 of the
manuscript).

**Interpretation rule (fixed now).** A mechanism is called **necessary in the tested scenario**
only if its primary outcome matches the prediction in ≥ 27/30 repetitions. If it does not, the
paper says so and claims no necessity. A3 is reported as a trade-off (agreement chosen by learn
time versus detect-only safety), not as a failure of the alternative.

## E2. Populated-state scaling (G7P) — highest value

**Question.** When do all N nodes hold the same, correct set of populated records, and how does
that time grow with N and with the amount of state?

- **Pre-load.** Before the barrier release, each node `i` learns `K = floor(L / N)` synthetic local
  records through the normal local-learn path, in a fixed order: MACs `02:c0:<i>:<j>` for
  j = 1..K, so origin `i` assigns them sequences 1..K under its epoch. The cluster then holds
  `N·K` records (= L when N divides L; the exact total is used). Capacity: 4,096 per node.
- **Independent reference set.** The harness computes, from the pre-load specification alone (not
  from any node), the expected record of every key: MAC, origin node id, epoch, sequence, owner
  DPID and owner port. Its canonical digest is SHA-256 over the records sorted by MAC, with fields
  in that order.
- **Completeness (per node).** A node is complete when its table holds exactly the reference set:
  the same keys and, for each key, the same MAC, origin, epoch, sequence, owner DPID and owner
  port (the node-local `is_local` flag and timestamps are excluded). The node checks this without
  writing per-entry events: each time an imported snapshot finishes, it checks its record count,
  and when the count first equals the reference total it computes the same canonical digest and
  emits `table_complete` with that digest and a timestamp. The harness counts a node as complete
  only if the digest equals the reference digest. At the end of the bring-up every node's digest
  is computed once more to confirm that the content did not change afterwards.
- **Design.** N ∈ {2, 4, 8, 16, 32}; L ∈ {0, 512, 3968}; 30 bring-ups per cell (450 in total).
  At L = 0 the tables agree trivially before the barrier, so **L = 0 reports only the mesh-startup
  time** (as today's G7) and serves as the startup reference.
- **Metrics.** Populated-state convergence time = barrier release → the last node's
  `table_complete` with a matching digest (L = 512 and 3968). Mesh-startup time (all
  `snapshot_received`) for every cell. Snapshot entries and bytes sent.
- **Timeouts.** Deadline 30 s after barrier release. A bring-up that misses it is retained and
  reported, with the fraction of complete nodes and of reference records held at the deadline,
  and any digest mismatch. Timing statistics use only the bring-ups in which every node completed
  with a matching digest; the number excluded is reported per cell.
- **Predictions.** (P1) every node completes with a matching digest within 30 s in all 300
  populated bring-ups; (P2) at every N, the median convergence time at L = 3968 exceeds that at
  L = 512, and both exceed the L = 0 startup median; (P3) no deferred-queue overflow or connection
  abort (there are no live updates during startup). No numeric bound is predicted for the growth;
  it is the measurement. A result above 30 s is still a publishable result and is reported as such.

## E3. Broadened churn (G9X)

G9's set-up and criteria C1–C4, generalized per origin. Each origin `o` streams frames from its
own host `h_o` with its own MAC ranges: stream A `02:a<o>:..` (distinct keys, each once) and
stream B `02:b<o>:00:00:00:01` (one key, repeated), alternating A, B. Stream length **16.0 s**,
t = 0 at the first frame.

| Condition | Origins | Rate per origin (total) | Partitions of node 4 (block → heal) | Peer-link impairment |
|---|---|---|---|---|
| X1 | nodes 1, 2, 3 | 20 /s (60 /s) | t = 3.0 → 8.0 s | none |
| X2 | node 1 | 100 /s (100 /s) | t = 3.0 → 8.0 s | none |
| X3 | node 1 | 20 /s (20 /s) | t = 3.0 → 8.0 s and t = 11.0 → 16.0 s | none |
| X4 | node 1 | 20 /s (20 /s) | t = 3.0 → 8.0 s | netem d = 20 ms, 1% loss |
| X5 | nodes 1, 2, 3 | 100 /s (300 /s) | t = 3.0 → 8.0 s and t = 11.0 → 16.0 s | netem d = 20 ms, 1% loss |

- **Deadlines.** Final deadline: 15 s after the last heal (and after the stream ends). In two-
  partition conditions, catch-up for the first partition is measured from the first heal and
  must occur before the second block (3 s); if it does not, that is reported as "not caught up
  between partitions" (a metric, not a criterion). C2 and C3 are judged at the final deadline.
- **Independent reference per origin.** For every origin: frames the generator sent (its own send
  log), updates the origin learned (its own `no_rule` events on its host port for its MACs), and
  the updates each peer accepted, identified by `(origin, epoch, sequence)`. Generator loss (sent
  but not learned) is reported separately; C1–C4 apply to the learned updates.
- **Criteria per origin.** C1: nodes that were never partitioned accept every learned update of
  that origin (stream B: all distinct, strictly increasing). C2: node 4 holds, by the deadline,
  every A key and stream B's latest record of every origin. C3: identical final records at all
  non-origin nodes for every key. C4: no conflict or invalid result for any stream key, except
  counted self-origin rejections.
- **Predictions.** X1–X4: C1–C4 hold in 30/30 each. X5 (stress): **C2 and C3** hold in ≥ 27/30;
  C1 and C4 are reported without a prediction. Deferred-queue overflows and connection aborts are
  counted in every condition (allowed by design, recovered by re-snapshot).
- **Reported.** Catch-up time per partition, final-state time, skipped intermediate updates per
  origin, detection time per partition, overflows and aborts, generator loss per origin. Conditions
  run in 30 shuffled blocks (one block = each condition once); seed fixed in the frozen protocol.

## E4. Durable epoch and safe restart (G10)

**Code change (v1.5.0).** Optional `DAIM_EPOCH_FILE`. At start the node reads the stored epoch,
uses stored + 1, and writes it back with `fsync` (file and directory) **before** it learns
anything or dials a peer. A missing file means a first start (epoch 1). If the file exists but
cannot be read or parsed, or the write or `fsync` fails, the node **refuses to start** (logged
error, non-zero exit) and never falls back to a default epoch. These storage-failure paths are
covered by unit tests, not by the network campaign. Without the variable, the node uses
`DAIM_OWNER_EPOCH` as today.

**Procedure (one repetition, fresh 4-node cluster).**
1. Block node 4's peer port (as in G6), so node 4 sees nothing of steps 2–4.
2. h2 sends 20 frames with distinct synthetic source MACs, then one frame from key X
   (`02:d0:00:00:00:01`). Origin 2 learns X with sequence 21 under epoch e; nodes 1 and 3 accept it.
3. `kill -9` node 2's process; restart it on the same switch with the same node id.
4. h2 sends one frame from X again. Origin 2 learns X again: under epoch e with sequence 1 (R0,
   control, today's behavior) or under epoch e + 1 (R1, epoch file).
5. Unblock node 4; wait up to 15 s.

**Pre-check (before the outcome is read).** In R0 the harness confirms from node 2's log that the
post-restart identity has the same epoch and a lower sequence than the pre-restart one; in R1 that
its epoch is e + 1. A repetition that fails the pre-check is reported, not counted.

**Measured.** Receivers 1 and 3: classification of the post-restart update. Receivers 1, 3 and 4:
final record of X (pre-restart or post-restart), and whether node 4 transiently held the
post-restart record. The **restarted origin (node 2)** is recorded separately: its own record of X
after step 4 (predicted post-restart in both R0 and R1, since a local learn overwrites).

**Predictions (30 repetitions each of R0 and R1).**
- R0: receivers 1 and 3 classify the post-restart update `stale_rejected` in 30/30, and the final
  record of X at receivers 1, 3 and 4 is the pre-restart record in 30/30.
- R1: receivers 1 and 3 classify it `updated` in 30/30, and the final record at receivers 1, 3
  and 4 is the post-restart record in 30/30.
- **Scope of the R1 claim:** restart of one node process with its epoch storage intact. Storage
  loss or corruption, simultaneous restarts, and restart of the whole VM are not tested.

## Order, effort and paper changes

1. Code for v1.5.0 (ablation flags, G6K/G8L, pre-load with digest and `table_complete`,
   multi-origin generator with send logs, epoch file, single-node restart in the harness) with
   unit tests and the sanitizer builds. Then freeze these protocols (git commit) before any run.
2. Runs, in order: E0 → E1 → E4 → E3 → E2. Expected VM time: about 2–3 days in total, in
   unattended blocks, scheduled so they do not overlap the DAIM-03 runs planned for January.
3. Paper: new Section 6.7 (ablation); Section 6.4 reports mesh startup (L = 0) and populated-state
   convergence (L = 512, 3968) in Table 6 and Figure 3; Section 6.3.3 (broadened churn); epoch
   fencing moves from a limitation to an implemented, tested feature with its stated scope
   (Sections 4.1, 7.5, 8). Artifact v1.5.0 released on GitHub and Zenodo **only with the author's
   approval**.
