# G9: update churn through a partition and heal

Pre-specified and frozen before execution on 2026-11-09 (this file's git commit is the freeze
point). Written before the gate code. Implementation must follow it; any deviation is recorded in
`G9_CHURN_RESULTS.md`, not by editing this file.

## Why

The companion paper's revision (COMNET-D-26-05698R1, response to Reviewer 5) states that churn
under sustained load "remains untested" and names it "future work (the follow-on DAIM-02/03
papers)". G6 tests one update during a partition. G9 asks the remaining question: **while updates
keep arriving before, during, and after a partition, does every node reach the expected final
state, and do the always-connected nodes accept every update?** The design also follows an external
review (OpenAI Codex, 2026-11-09). That review pointed out that final-state agreement alone cannot
reveal a lost intermediate update if a later update replaces it, so the gate traces accepted
update identities.

## Set-up (fixed)

- Same 4-node chain as G1–G8 (h1-s1-s2-s3-s4-h4; one DAIM process per switch; full peer mesh with
  the i<j dial rule). A fresh Mininet/cluster per repetition; full teardown after.
- Origin: node 1. The harness sends raw Ethernet frames from h1 (AF_PACKET on h1-eth0), EtherType
  0x88B5, destination `02:00:00:00:fe:fe`. That destination is never a source, so every frame is a
  table miss: node 1 locally learns the frame's source MAC (new sequence number) and floods the
  frame without installing a flow.
- Two interleaved streams, alternating A, B, A, B, …, 160 frames at a fixed **20 frames/s** for
  **8.0 s** (stream time t = 0 … 8 s):
  - **Stream A (distinct keys):** 80 MACs `02:a9:00:00:00:01` … `02:a9:00:00:00:50`, each sent once.
    No update can replace another, so every A key must appear at every node.
  - **Stream B (same key):** one MAC `02:b9:00:00:00:01`, sent 80 times. Each frame is a new
    update to the same key.
- Partition: the same OS-level partition as G6 (iptables DROP on node 4's peer listen port; node 4
  never dials). Applied at t = 1.5 s and removed ("heal") at t = 6.5 s (5.0 s partition, longer
  than the 3 s `TCP_USER_TIMEOUT`). Updates therefore arrive before, during, and after the
  partition.
- After the stream ends, the harness waits up to **15 s after heal** for node 4.

## Ground truth and traces

- **Issued updates:** node 1's `no_rule` events with `in_port == 1` and `mac_src` in A or B. Each is
  one local learn, so one new sequence number. `n_A` = distinct A MACs learned; `n_B` = B learns.
- **Accepted updates:** each node's `apply` events with `origin_node_id == 1`, MAC in A or B, and
  result `new` or `updated`. They are identified by `(origin, owner_epoch, sequence)`. Live and
  snapshot-import applies both produce `apply` events.
- **Final record** of a key at a node = the last accepted update for that key at that node.
- Generator loss (frames sent by h1 that node 1 never learned) is reported separately. It is not
  a dissemination failure, and checks C1–C4 apply to the issued updates.

## Pass criteria (all must hold)

- **C1 — connected nodes lose nothing (nodes 2 and 3).** Every learned A key has an accepted update.
  For B, the number of accepted updates equals `n_B`, their sequences are all distinct, and they
  were accepted in strictly increasing sequence order.
- **C2 — the partitioned node converges (node 4).** Within 15 s after heal, node 4 has an accepted
  update for every learned A key. Its final B sequence equals the highest B sequence accepted at
  node 2.
- **C3 — final-state agreement.** For every A and B key, the final `(origin, epoch, sequence)` is
  identical at nodes 2, 3, and 4.
- **C4 — no spurious conflicts.** No `ownership_conflict` or `invalid` result for any A or B key at
  any node.

## Reported metrics (not pass criteria)

- **Catch-up time:** from heal until node 4 holds every update issued before heal. That means
  every A key learned before heal, plus a B record with sequence ≥ the highest B sequence that node 2
  accepted with `learned_at_ns` before heal. Measured from node 4's own event timestamps.
- **Skipped intermediate B updates at node 4:** (B updates accepted at node 2) − (B updates accepted
  at node 4). By design these are > 0: a snapshot carries only the latest record per key. They are
  reported as "superseded, never delivered", not as losses.
- Stream updates node 4 accepted while the partition was in place; detection time (first
  `disconnected` lifecycle event at nodes 1–3 after the partition starts); generator loss.

## Repetitions and analysis

- 30 repetitions, each with a fresh cluster, run sequentially at low priority (`nice`), one VM
  (`daim-lab-qemu`), with per-repetition checkpoints (each repetition writes its own evidence
  files).
- Median, p95, maximum, and a bootstrap 95% CI on the median (2000 resamples, seed 20260810) for
  catch-up time and skipped-update count.
- Up to 3 smoke runs before the campaign, to debug the harness only. They are retained, labeled
  `smoke`, and not used for any claim. If the harness changes after the campaign starts, the
  campaign restarts in a new directory and the earlier partial campaign is retained.

## Predictions (pre-specified; any failure is reported as failed)

- **P1:** 30/30 repetitions pass C1–C4.
- **P2:** generator loss is 0 in at least 29/30 repetitions.
- **P3:** catch-up time median ≤ 1.5 s and maximum ≤ 5 s.
- **P4:** skipped intermediate B updates at node 4 > 0 in 30/30 repetitions (design sanity check:
  snapshot recovery conveys the latest state, not the history).

## Scope of the conclusion

Any claim is bounded by what was tested: one origin, 20 updates/s, one 5 s partition of one node,
4 nodes, peer transport over loopback on one host. The gate does not test multiple concurrent
origins, higher rates, repeated partitions, or loss on the peer links.
