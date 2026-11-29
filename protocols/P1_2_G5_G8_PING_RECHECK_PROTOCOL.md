# P1-2: G5/G8 unrelated-traffic re-check with a corrected ping checker

Pre-specified and frozen before execution on 2026-11-29 (this file's git commit is the freeze
point). Results must not change this file; deviations are recorded in a separate results note.

## Why

An external audit (2026-11-29) found that the unrelated-traffic check in G5 and G8
(`network/distributed_prototype_gate.py`, artifact v1.3.0, lines 405 and 691) tested
`"0% packet loss" in output`. That substring also occurs in `50% packet loss` and
`100% packet loss`, and the raw `ping` output was not stored. The reported campaign therefore does
not show that unrelated traffic was delivered in G5 or G8. This re-check measures it.

## Change to the harness (the only one)

- `ping_all_received(output)` parses `N packets transmitted, M received` and returns true only if
  N > 0 and M = N. It replaces the substring test in G5 and G8.
- G5 and G8 now store the raw `ping` output and the transmitted and received counts.
- Nothing else in the gates, the C library, or the node code changes. The C library is the one
  built for the November campaigns (SHA-256 95c68f29…). Harness hashes are recorded with the run.

## Procedure

- VM `daim-lab-qemu` (Ubuntu 24.04 ARM64, 6 vCPU, 10 GiB), same as the G9 and netem campaigns.
- `network/campaign_distributed.py`, 30 repetitions, base seed 20260810, one fresh process and
  cluster per repetition, sequential, `nice -n 10`. Gate order is unchanged
  (G1–G4, G6, G8, G5).
- Exactly 30 repetitions. A repetition is re-run only if it ends with an infrastructure error before
  G8 starts (no G8 or G5 result); every such case is recorded. No repetition is re-run because of
  its result.

## Outcomes

- **Primary.** For G5 and for G8 separately: the number of repetitions in which the unrelated ping
  (h2 to h3, `ping -c 2 -W 1`) received 2 of 2, 1 of 2, and 0 of 2.
- **Secondary.** Pass/fail of every gate condition as judged by the corrected harness. These
  repetitions do not replace the reported August campaign (Tables 2 and 3); they are reported as a
  separate re-check only.

## Predictions (pre-specified; any failure is reported as failed)

- **P1:** In G5, the unrelated ping receives 2 of 2 in all 30 repetitions.
- **P2:** In G8, the unrelated ping receives 2 of 2 in all 30 repetitions.
- **P3:** Every other gate condition passes in all 30 repetitions.

## Reporting rule

- If P1 or P2 fails, the manuscript states that unrelated traffic was not always delivered, with the
  counts, and makes no claim of unaffected traffic for that gate.
- If both hold, the manuscript may state that unrelated traffic was delivered (2 of 2) in 30 of 30
  re-check repetitions, and must still say that the original campaign's check was invalid.
