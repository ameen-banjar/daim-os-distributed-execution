# P0-1: Single-Core baseline re-run with the corrected Packet-In instrument

Pre-specified and frozen before execution on 2026-11-09 (this file's git commit is the freeze
point). Results must not change this file; deviations are recorded in a separate results note.

## Why

DAIM-02's Table 4 single-Core column (13.99 ms dispatch-to-confirmed median; 0.00085 ms Core
decision median; `campaign_single_core_20260810T143506Z.json`) was collected with
`packetin_latency_breakdown.py`. The companion paper's revision (COMNET-D-26-05698R1, Section 5.6)
found that instrument's destination-only capture inadequate and replaced it with a corrected
instrument. DAIM-02 must use the corrected instrument too.

## Instrument (unchanged, byte-identical to the companion paper's frozen run)

`experiments/network/` in the DAIM-Program repository. SHA-256 (first 12 hex), verified equal to
the companion artifact v1.1.1 and to `s56_corrected_official_20261001/frozen_parameters.json`:

| File | SHA-256 |
|---|---|
| s56_corrected_runner.py | f9527fcdc64d… |
| s56_corrected_controller.py | 965ccdfc8277… |
| s56_measurement.py | 45413a231fc8… |
| test_s56_measurement.py | 08015415c426… |
| daim_core_bridge.py | 6677f8bdea8e… |
| implementation/build-s56/libdaim_core.so | c006b7bb603e… |

The runner's own hash gate refuses the official phase if any of these differ from the verification
phase.

## Environment

Lima VM `daim-lab-qemu` (Ubuntu 24.04 ARM64, 6 vCPU, 10 GiB), the same VM as the DAIM-02 campaigns
and the companion paper's corrected run. One process at a time, sequential trials. No other
Mininet work runs on the Mac during the run.

## Procedure

1. `sudo python3 s56_corrected_runner.py --phase verify --out <ARTIFACT>/results/network/single_core_corrected/verify_<UTC>`.
   Expected: 21/21 verification checks (7 scenarios × 3 modes) pass.
2. `sudo python3 s56_corrected_runner.py --phase official --verification-dir <verify dir> --out <ARTIFACT>/results/network/single_core_corrected/official_<UTC>`.
   This is the runner's fixed schedule: 30 blocks × 3 modes (process_per_rule, persistent,
   reactive_osken), with mode order shuffled per block using the runner's frozen seed. The schedule
   is not modified, so the instrument stays byte-identical.
3. `<ARTIFACT>` = `02_DAIM_Distributed_Execution/daim-os-distributed-execution` (DAIM-02 artifact).

## What DAIM-02 reports (fixed in advance)

- The **process_per_rule** mode is DAIM-02's single-Core baseline (the same mode as the superseded
  run). Persistent and reactive_osken trials are collected because the schedule is fixed. They are
  retained in the artifact and are not used for DAIM-02 claims.
- Metrics over eligible process_per_rule trials (`eligible_timing == true`):
  - Core decision time = `c_decision_done_ns − c_entry_ns` (same definition as the superseded run's
    `core_decision_ms`).
  - Dispatch-to-confirmed latency = the runner's `latency_ns`.
  - Median, p95, maximum, and a bootstrap 95% CI on the median (2000 resamples, seed 20260810, the
    same estimator as DAIM-02's other tables).
- No comparison with the companion paper's numbers is made; this run is DAIM-02's own.

## Predictions (pre-specified; any failure is reported as failed)

- P1: verification 21/21 pass.
- P2: at least 28 of 30 process_per_rule trials are eligible.
- P3: Core decision median < 0.01 ms, and at least two orders of magnitude below DAIM-02's G1
  per-repetition median dissemination latency (0.177 ms), i.e. < 0.00177 ms. If P3 fails, the
  abstract and Section 6.5 sentence "two orders of magnitude" is changed to match the data.
- P4: dispatch-to-confirmed median between 5 ms and 40 ms (wide band; the value is reported
  whatever it is).

## Stopping rule

Run once. If the verification phase fails, stop and record why; do not edit the instrument to make
it pass. If the official phase aborts mid-run, keep the partial `attempts.jsonl`, record the
abort, and re-run once into a new directory.
