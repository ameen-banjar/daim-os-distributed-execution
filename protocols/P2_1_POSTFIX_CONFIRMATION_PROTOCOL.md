# P2-1: post-fix confirmation of every distributed campaign (transport v1.4.0)

Pre-specified and frozen before execution on 2026-11-29 (this file's git commit is the freeze
point). Results must not change this file; deviations are recorded in a separate results note.

## Why

An external audit (2026-11-29) found a window in the peer transport. A node took the table copy for a
peer's snapshot request inside the snapshot exchange, but it marked the connection eligible for live
updates only after the whole exchange. So a local learn made after the copy and before the end of
the exchange was in neither the snapshot nor the live stream. A new unit test
(`test_peer_transport`, "snapshot-to-ready window") reproduces it: it fails on v1.3.1 and passes
after the fix.

## The fix (the only code change)

`run_connection()` now sets `conn->ready` right after the HELLO handshake, before
`exchange_snapshots()`. Every local learn is then either in the table copy (learned before `ready`)
or sent live (learned after). The peer already queues live updates that arrive during its own
exchange and applies them after its snapshot, and the `(owner_epoch, sequence)` rules reject any
duplicate. `make check`, ThreadSanitizer, and AddressSanitizer/UBSan pass in the Linux VM. The
library is rebuilt in the VM (SHA-256 7f34b8e0…). Gate harnesses are unchanged (G5/G8 include the
v1.3.1 ping checker).

## Procedure

VM `daim-lab-qemu` (Ubuntu 24.04 ARM64, 6 vCPU, 10 GiB, kernel 6.8.0-142). One script
(`network/run_p21_postfix.sh`) runs, sequentially at `nice -n 10`, with a fresh cluster per
repetition and harness hashes recorded:

1. G1-G6 and G8: `campaign_distributed.py`, 30 repetitions, base seed 20260810.
2. G9: `run_g9_campaign.sh`, 30 repetitions.
3. G7: `scaling_prototype_gate.py --repetitions 30` (N = 2, 4, 8, 16, 32).
4. Netem: `run_p11_campaign.sh`, 30 blocks x 8 conditions (same schedule seeds as P1-1).

Exactly these repetitions. A repetition is re-run only after an infrastructure failure that produces
no result file; each case is recorded. No repetition is re-run because of its result.

## Predictions (pre-specified; any failure is reported as failed)

- **Q1.** G1-G6 and G8 each pass 30/30; in G5 and G8 the unrelated ping receives 2 of 2 in 30/30.
- **Q2.** G7 passes 30/30 at every N, and connection-establishment events equal N(N-1) in every
  repetition.
- **Q3.** G9: C1, C2, C3, and C4 (with deviation D1) hold in 30/30; generator loss 0; catch-up
  median <= 1.5 s and max <= 5 s.
- **Q4.** Netem: the four P1-1 predictions, unchanged. On the P1-1 result, P1-1's P3 (median
  detection 3.0-3.6 s in every condition) is expected to fail again at d = 50 ms; it is reported
  either way.
- **Q5.** Headline medians stay close to the v1.3 campaigns: G1 median of per-repetition medians
  <= 0.30 ms; G6 detection median 3.0-3.6 s; G7 median at N = 32 <= 150 ms.

## Reporting rule

- The manuscript reports these post-fix results next to the v1.3 results, states the fix as a
  defect found by external audit, and states any failed prediction as failed.
- If Q1-Q3 hold, the manuscript may say the reported behavior was reproduced on the fixed
  transport. If any fails, the manuscript reports the failure and does not make that claim.
