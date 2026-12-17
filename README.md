# DAIM-OS Distributed Execution Artifact

Reproducibility artifact for the paper:

**"Distributing the DAIM-OS Table-and-Signal Contract: Independently Executing
Per-Switch Cores, Explicit State Semantics, and a Repeated-Trial
Evaluation"** — Ameen Banjar (2026). Paper 2 in the DAIM six-paper program.

This repository contains only the code, raw data, logs, and figures cited by
that paper. It is deliberately scoped to that single paper: the author's
related work on autonomous link recovery, cross-environment reproducibility,
policy-conflict resolution, and intent assurance are separate, independent
contributions with their own artifacts, not included here.

## v1.5.1 (2026-12-17): documentation corrections; no system code or data changed

An internal review of the manuscript against this repository found that the README still pointed to
older runs, and that some notes overstated what the commit history shows. This version corrects the
documentation and adds one analysis script. The C code, the harnesses, and every result file are
unchanged from v1.5.0.

- **Where each result comes from.** The table below maps every result in the paper to its run
  folder and the command that regenerates it. Earlier README sections describe each version as it
  was released, so their commands regenerate the runs of that time, not necessarily the ones the
  paper reports.
- **Repetition count.** The P3 campaign ran 900 repetitions: E0 60, and 840 for E1-E4 (E1 180,
  E4 60, E3 150, E2 450). E1 has six arms of 30, because A1 ran twice (G6K and G9). The v1.5.0
  notes said "840 repetitions" for the whole campaign folder, which also holds E0.
- **Protocol freezes.** The commit history shows that each protocol was committed before its
  harness code was committed and before its first repetition. It does not show when the harness
  code was written. Hence, the notes now say "frozen before execution", which the record supports.
  The protocol files themselves are unchanged.
- **G10 key count.** `analysis/p3_e4_key_count.py` counts the restarted origin's 20 other
  pre-restart keys in every node's final table. Node 4 missed all 20 in 27 of 60 repetitions, and
  the restarted origin held none of them in 60/60. See `P3_RESULTS.md`, section E4.
- **v1.5.0 archive.** The Zenodo archive of v1.5.0 (doi:10.5281/zenodo.25034475) holds the notes
  as first released. Two of their statements were corrected on 2026-12-10 (commit 70a3426): the E1
  ablation shows three mechanisms necessary, not four (A3 shows a trade-off between two conflict
  policies), and the E4 node sets. This version archives the corrected text.
- **Citation.** `CITATION.cff` now carries the concept DOI (doi:10.5281/zenodo.21878193), which
  always resolves to the latest version. Each version's own DOI is on its Zenodo page.

### Where each result in the paper comes from

Paths are under `results/network/distributed/` unless stated. "v1.4.0" runs used the transport of
that version; "v1.5.0" runs used the P3 code, whose new behaviors are off by default. Run every
command from the repository root inside the VM, after building the C library
(`make -C implementation all`).

| Paper result | Run (version) | Regenerate the reported values |
|---|---|---|
| Tables 2 and 3, Section 6.3 (G1-G6, G8, 30 repetitions) | `campaign_distributed_20261129T202953Z.json` with its `_raw_` and `_manifest_` files; run record `p21_postfix/run_20261129T202953Z/` (v1.4.0) | the summary file holds the medians and CIs; rerun with `network/run_p21_postfix.sh` |
| Table 4 (G9) | `g9/campaign_20261129T204725Z/` (v1.4.0) | `g9_campaign_summary.json`; final-state time: `python3 analysis/g9_final_state_time.py results/network/distributed/g9/campaign_20261129T204725Z` |
| Table 5 (netem, 240 repetitions) | `p11_netem/campaign_20261129T213612Z/` (v1.4.0) | `p11_campaign_summary.json`; rerun with `network/run_p11_campaign.sh`, summarize with `network/p11_campaign_summary.py` |
| Table 6 (G9X) | `p3/campaign_20261209T142452Z/E3/` (v1.5.0) | `python3 analysis/p3_e3_churn.py results/network/distributed/p3/campaign_20261209T142452Z` |
| Table 7 (G7 startup, N = 2..32) | `scaling_summary_g7_20261129T205502Z.json` (v1.4.0) | `python3 analysis/figure3_g7_scaling.py results/network/distributed/scaling_summary_g7_20261129T205502Z.json <out>` |
| Table 8 and Figure 3 (G7P) | `p3/campaign_20261209T142452Z/E2/` (v1.5.0) | `python3 analysis/p3_e2_scaling.py <campaign>`; Figure 3: `python3 analysis/figure3_p3_scaling.py results/network/distributed/scaling_summary_g7_20261129T205502Z.json <campaign> <out_stem>` |
| Table 9, single-Core column | `results/network/single_core_corrected/official_20261109T062358Z/` | `daim02_single_core_summary.json`, from `network/daim02_single_core_corrected_summary.py` |
| Table 9, no-exchange column | `gate_results_no_exchange_20260810T142307Z.json` and its 30 `raw_events_no_exchange_20260810T142307Z_rep*.jsonl` files (2026-08-10; the two-repetition run `20260810T134007Z` was a harness check) | `cd network && sudo python3 gate_no_exchange.py --repetitions 30` |
| Table 11 (ablation, G6K and G8L) | `p3/campaign_20261209T142452Z/E1/` (v1.5.0) | `python3 analysis/p3_e1_ablation.py <campaign>` |
| Table 12 (G10 restart) | `p3/campaign_20261209T142452Z/E4/` (v1.5.0) | `python3 analysis/p3_e4_restart.py <campaign>`; key count: `python3 analysis/p3_e4_key_count.py <campaign>` |
| Section 6.3, re-test on v1.5.0 (E0) | `p3/campaign_20261209T142452Z/E0/`, `campaign_distributed_20261209T142452Z.json`, and `g9/campaign_20261209T144237Z/` | `E0/g1_g8_stdout.txt` and `E0/g9_stdout.txt` hold the summaries |
| The whole P3 campaign | `p3/campaign_20261209T142452Z/` | `cd network && sudo nice -n 10 python3 p3_campaign.py --out <dir>` (shuffled blocks, resumable) |

`<campaign>` is `results/network/distributed/p3/campaign_20261209T142452Z`. The post-hoc identity
checks of Sections 6.3 and 6.4 and the retransmission probe of Section 6.3.2 are supplementary files
of the paper, not part of this repository.

## v1.5.0 (2026-12-10): strengthening experiments E0-E4 (P3)

Four experiments answer the objections a reviewer is most likely to raise, plus a re-test of the
listed gates on the new code. The protocol was frozen before execution, and committed before any harness
code was committed (`protocols/P3_STRENGTHENING_PROTOCOL.md`; wording corrected in v1.5.1), and a pre-run note fixed what it left open (seeds
20261209, harness details, smoke-run record; `protocols/P3_PRE_RUN_NOTES.md`). Every new behavior
is behind an environment variable whose default is the v1.4.0 behavior.

- **Code.** `DAIM_ABLATION` (`implementation/include/daim_ablation.h`) selects one of four
  ablations: `no_snapshot`, `no_version_check`, `lww_conflict`, `no_host_port_filter`.
  `DAIM_EPOCH_FILE` (`implementation/src/daim_epoch_store.c`) gives a node a durable epoch: stored
  value + 1, written back with `fsync` of the file and its directory before the node learns or
  dials; an unreadable or unwritable file stops the node (no fallback). New unit tests
  `tests/test_ablation.c` and `tests/test_epoch_store.c`; `make check`, ASan/UBSan/LSan, and TSan
  are clean in the Linux VM.
- **Harnesses.** G6K and G8L (`network/distributed_prototype_gate.py --g6k --g8l`), G10 restart
  (`network/restart_gate_g10.py`), G9X multi-origin churn (`network/churn_gate_g9x.py`,
  `network/g9x_eval.py`), G7P populated-state scaling (`network/populated_scaling_g7p.py`), and the
  campaign driver `network/p3_campaign.py` (shuffled blocks, resumable, infra-fault-only retries).
- **Campaign.** `results/network/distributed/p3/campaign_20261209T142452Z/` (900 repetitions: E0 60
  and E1-E4 840, all completed on the first attempt; count corrected in v1.5.1; E0's G9 part is in `results/network/distributed/g9/campaign_20261209T144237Z/`).
  Results note: `results/network/distributed/p3/P3_RESULTS.md`. Smoke runs (harness debugging
  only, never pooled): `results/network/distributed/p3/smoke/`.
- **Results.** E0: every gate 30/30 and every timing inside its band. E1: the snapshot exchange,
  duplicate and stale rejection, and the host-port filter each necessary in its tested scenario;
  replacing conflict rejection with last-writer-wins made the nodes agree, so A3 shows a trade-off
  between two conflict policies, not that rejection is necessary. E3: G9X passed C1-C4 for every origin in 150/150.
  E2: all 300 populated bring-ups digest-verified (N = 32, L = 3968: median 1.47 s). E4: with the
  epoch file, all four nodes held the post-restart record in 30/30. **Two predictions
  failed** and are reported: E4 R0 final record 15/30: the restarted origin disagreed with at least
  one receiver in 30/30, and receivers 1, 3, and 4 disagreed with each other in 15/30 (an idle peer
  link was never declared broken, so node 4 missed a snapshot; h2 used the same port before and
  after the restart, so the records differ in version, not location), and E2 P2 at N = 4 (0.6 ms, overlapping CIs).
- **Analysis.** `analysis/p3_e1_ablation.py`, `p3_e4_restart.py`, `p3_e3_churn.py`,
  `p3_e2_scaling.py` (writes `analysis/p3/e2_table6.csv`, the paper's Table 8), and
  `analysis/figure3_p3_scaling.py` (the paper's Figure 3, `analysis/p3/figure3_p3.*`). Each takes
  the campaign directory as its argument.

## v1.4.0 (2026-11-30): transport window fixed; every campaign re-run

The same external audit found a window in the peer transport (defect 9 in the paper). A node took
the table copy for a peer's snapshot request inside the snapshot exchange, but marked the
connection `ready` (eligible for live updates) only after the whole exchange. A local learn
between the two reached that peer neither in the snapshot nor live.

- Fix (`implementation/src/daim_peer_transport.c`, `run_connection()`): `ready` is set right
  after the HELLO handshake, under the transport lock, before `exchange_snapshots()`. A learn
  before the copy is in the copy; a learn after it is sent live; an overlap is rejected as a
  duplicate. The peer's deferred queue (defects 6 and 7) handles live updates that arrive during
  its own exchange.
- Test: `implementation/tests/test_peer_transport.c`, "snapshot-to-ready window". A raw peer
  completes HELLO, reads the full snapshot, and withholds its own end marker; the node then learns
  a host, which must reach the peer live. It fails on v1.3.1 and passes on v1.4.0. `make check`,
  ThreadSanitizer, and ASan/UBSan pass in the Linux VM.
- Re-run (P2-1), pre-specified and frozen before execution
  (`protocols/P2_1_POSTFIX_CONFIRMATION_PROTOCOL.md`): `network/run_p21_postfix.sh` runs G1-G6
  and G8 (30), G9 (30), G7 (30 per size), and the netem campaign (240) with unchanged harness
  code. Run record: `results/network/distributed/p21_postfix/run_20261129T202953Z/`; results
  note: `results/network/distributed/p21_postfix/P2_1_RESULTS.md`. Every gate passed in every
  repetition. One netem prediction (P2, latency excess at most 1.0 ms) failed at d = 50 ms
  (1.24-1.27 ms), and P3 failed there again, as expected.
- `analysis/figure3_g7_scaling.py` regenerates Figure 3 and Table 6 from a G7 summary
  (`python3 analysis/figure3_g7_scaling.py results/network/distributed/scaling_summary_g7_20260813T051346Z.json out`).
  `analysis/g9_final_state_time.py` computes the G9 final-state time of Table 4
  (`python3 analysis/g9_final_state_time.py results/network/distributed/g9/campaign_20261109T071843Z`).
  These two commands name the runs and table numbers of that time. The paper now reports the
  v1.4.0 re-runs (`scaling_summary_g7_20261129T205502Z.json`, its Table 7, and
  `g9/campaign_20261129T204725Z`); see "Where each result in the paper comes from" under v1.5.1.

## v1.3.1 (2026-11-29): G5/G8 ping check corrected and re-run; frozen protocols added

An external audit found that the unrelated-traffic check in G5 and G8
(`network/distributed_prototype_gate.py`) tested `"0% packet loss" in output`, which also
matches `50%` and `100% packet loss`, and that the raw `ping` output was not stored. So the
earlier campaigns do not show that unrelated traffic was delivered in G5 or G8.

- Fix: `ping_all_received()` parses `N packets transmitted, M received` and passes only if
  N > 0 and M = N. G5 and G8 now store the raw output and both counts. Nothing else changed.
- Re-check (P1-2), pre-specified and frozen before execution
  (`protocols/P1_2_G5_G8_PING_RECHECK_PROTOCOL.md`): `network/run_p12_ping_recheck.sh`,
  30 repetitions of `campaign_distributed.py` (base seed 20260810). Evidence:
  `results/network/distributed/p12_ping_recheck/run_20261129T200105Z/` and
  `results/network/distributed/campaign_distributed_raw_20261129T200105Z.json`.
  Result: unrelated ping 2 of 2 received in 30/30 repetitions in both G5 and G8; every gate
  condition 30/30; all three predictions held. These repetitions do not replace the reported
  August campaign; they settle only this check.
- `protocols/`: the four pre-specified protocols (single-Core baseline re-run, G9, netem, and
  the G5/G8 re-check), byte-identical to the frozen files, with the freeze commit and time of
  each and the G9 deviation record. The G9 and P1-1 paragraphs below refer to them.

## v1.3.0 (2026-11-28): single-Core baseline re-measured with the corrected instrument

The companion paper's revision (Computer Networks, COMNET-D-26-05698R2, Section 5.6)
found that its original Packet-In capture (`packetin_latency_breakdown.py`) matched
on destination IP only and could time an unmeasured warm-up packet. That paper
replaced it with a corrected instrument. This version re-measures this paper's
single-Core baseline with that corrected instrument, unmodified:

- `network/s56_corrected_runner.py`, `s56_corrected_controller.py`,
  `s56_measurement.py`, `test_s56_measurement.py`: byte-identical copies of the
  companion artifact v1.1.1 (doi:10.5281/zenodo.23120741) instrument.
- `network/daim02_single_core_corrected_summary.py`: this paper's summary
  (process-per-rule mode only; median, p95, max, bootstrap 95% CI with 2000
  resamples, seed 20260810).
- `results/network/single_core_corrected/verify_20261109T062358Z/` (21/21 checks)
  and `official_20261109T062358Z/` (30 blocks x 3 modes, all 90 trials eligible;
  `daim02_single_core_summary.json`).

Result (process-per-rule, n=30): Core decision median 0.000875 ms; dispatch-to-
confirmed median 13.01 ms. The protocol and its predictions were pre-specified and
frozen before execution; all four predictions held. The superseded
`campaign_single_core_*.json` files (old instrument) are retained and no longer
used for any claim. `manifest.sha256` is regenerated (it had gone stale after the
v1.2.1 README/CITATION edits).

**G9 (new gate): update churn through a partition and heal.** Pre-specified
and frozen before execution (protocol `protocols/G9_CHURN_PROTOCOL.md`; wording corrected in v1.5.1). `network/churn_gate_g9.py` (one repetition),
`network/run_g9_campaign.sh` (30 sequential repetitions), and
`network/g9_campaign_summary.py`. Evidence: `results/network/distributed/g9/`
(`smoke/`: three harness-debugging runs, not used for claims;
`campaign_20261109T071843Z/`: 30 repetitions with raw events, results,
manifests, harness hashes, and `g9_campaign_summary.json`). Result: 30/30 pass
with deviation D1 (the origin's self-origin `invalid` rejections of its own
records returned in reconnect snapshots are counted, not failed); 0/30 exactly as
frozen, for that reason only. Catch-up after healing median 0.302 s (max
0.346 s). Build `implementation/build/libdaim_distributed.so` first
(`make -C implementation build/libdaim_distributed.so`).

**P1-1 (new campaign): G1 and G6 under netem link delay and loss.**
Pre-specified and frozen before execution (protocol
`protocols/P1_1_NETEM_PROTOCOL.md`; wording corrected in v1.5.1). `network/netem_gate_p11.py`
(one repetition: `tc`/netem on `lo` matching only peer-transport TCP ports
16800-16807, then the unchanged `gate_g1` and `gate_g6`), `network/run_p11_campaign.sh`
(30 blocks x 8 conditions, shuffled per block with seed 20260810+block, sequential,
300 s limit per repetition, resumable), and `network/p11_campaign_summary.py`.
Conditions: one-way delay 0/5/20/50 ms x random loss 0/1%. Evidence:
`results/network/distributed/p11_netem/` (`smoke/`: one harness-debugging run,
not used for claims; `campaign_20261109T114015Z/`: 240 repetitions with raw events,
results including `tc -s` statistics, manifests, schedule, harness hashes, and
`p11_campaign_summary.json`). Result: 240/240 pass; median G1 latency minus d at most
0.98 ms; median G6 reconvergence at most 0.23 s; median G6 detection 3.29-3.63 s,
growing with delay, so the pre-specified detection bound (3.6 s) failed at d = 50 ms.
Run inside the VM from `network/`: `./run_p11_campaign.sh` (requires sudo, Mininet,
and the built `libdaim_distributed.so`).

To reproduce: build the Core library into `implementation/build-s56/`
(`make -C implementation BUILD=build-s56`), then inside the VM run
`sudo python3 network/s56_corrected_runner.py --phase verify --out <dir>` and
`--phase official --verification-dir <dir> --out <dir2>`.

## v1.2.0 (2026-08-13): two further defects found and fixed

A second, independent code-level review of `v1.1.0` found and fixed two more real defects:

1. **The deferred-update queue could still silently drop an update on overflow.**
   `v1.1.0`'s fix for the connection-setup race (below) queued a live
   `HOST_LOCATION_UPDATE` arriving mid-setup in a small bounded buffer
   (`MAX_DEFERRED_UPDATES`, 16 entries) — but if a 17th update arrived
   before the buffer drained, it was silently dropped, reproducing exactly
   the data-loss failure mode the queue was built to close. Fixed by
   aborting the connection on overflow instead: the dialing side's own
   pre-existing reconnect loop (bounded exponential backoff, already
   required for ordinary link loss) turns that into a fresh reconnect and
   snapshot pull, and by the time that happens the peer that sent the
   overflowing update has already applied it to its own local table, so
   the new snapshot carries it as ordinary state rather than losing it. A
   dedicated unit test (`test_peer_transport.c`) exercises this path
   directly with a raw-socket peer that withholds `STATE_SNAPSHOT_END`
   while sending seventeen updates.
2. **G7's `convergence_s` excluded the very work it was timing.** Peer
   dialing could start, and a small cluster could even fully converge,
   *during* `build_cluster`'s own staged per-node launch — before the
   harness's clock started, since nothing gated when dialing began
   relative to when timing began. This silently understated convergence
   time by an amount that grew with cluster size (the staged launch's own
   duration is `0.5 s × N`), manufacturing an apparent scaling plateau at
   N=16–32 out of a measurement artefact. Fixed with a barrier: node
   processes now hold every outbound `add_peer` call behind a
   `DAIM_PEER_BARRIER_FILE` the harness creates only once every node is
   already OpenFlow-ready, so "peers start dialing" and "the clock starts"
   are the same instant. The corrected campaign shows no plateau at all —
   convergence time grows smoothly and monotonically across N=2..32.

Both are narrated in full in the paper's Section 6.6 and its supplementary material (S4, S5). All G7 evidence in
`results/` was re-generated after both fixes (G1–G6/G8 were also re-run to
confirm no regression from the queue-overflow fix); pre-v1.2.0 evidence
remains on the `v1.1.0` and `v1.0.0` releases/tags.

## v1.1.0 (2026-08-12): two additional defects found and fixed

A post-v1.0.0 code audit of the transport and instrumentation layers found and
fixed two further real defects, on top of the four `v1.0.0` already reported:

1. **G1 propagation latency measured nothing.** The callback reporting each
   applied update received the raw struct decoded off the wire, and for a
   freshly learned local record the *origin* sets `applied_at_ns` equal to
   `learned_at_ns` before ever sending it — so every downstream latency
   computation (`applied_at_ns - learned_at_ns`) subtracted a value from
   itself, always exactly zero regardless of true delay. Fixed by stamping
   `applied_at_ns` with the *receiver's* own `monotonic_ns()` immediately
   before the callback fires (`daim_peer_transport.c`). Every
   propagation-latency number in the paper was re-measured after this fix.
2. **A live update could race past its own connection's handshake.**
   `daim_peer_transport_disseminate` selected send targets by a connection's
   `active` flag alone, set the instant a socket was accepted — before the
   HELLO handshake or snapshot exchange even began — and `exchange_snapshots`
   silently discarded any unexpected message type (`HOST_LOCATION_UPDATE`
   included) that arrived during that window. Fixed with a second `ready`
   flag, gated dissemination, and a bounded queue that applies any
   early-arriving update once the connection's own snapshot phase completes,
   instead of dropping it.

Both are narrated in full, with the exact code paths and fixes, in the
paper's Section 6.6 and its supplementary material (S3, S4). All G1/G6/G7/G8 evidence in `results/` was
re-generated after both fixes; the pre-fix v1.0.0 evidence is not included
here (it remains on the `v1.0.0` release/tag for anyone who wants it).

## Relationship to Paper 1 and the DAIM-OS specification

This artifact **extends, without modifying**, the C Core reconstructed by
Paper 1 of this programme:

- Paper 1 artifact: https://github.com/ameen-banjar/daim-os-packetin-artifact
  (v1.1.1, DOI: https://doi.org/10.5281/zenodo.23120741; version-independent
  concept DOI 10.5281/zenodo.21441309)
- Paper 1 manuscript: "Reconstructing a Bounded DAIM-OS Table-and-Signal Control
  Path: A Single-Instance, Executable OpenFlow 1.3 Artifact and Evaluation" — under
  review (second revision submitted 28 November 2026), *Computer Networks*, manuscript COMNET-D-26-05698R2.
- DAIM-OS specification: https://github.com/ameen-banjar/DAIM-OS
  (DOI: https://doi.org/10.5281/zenodo.21426560)

`implementation/` here includes the base Core, adapters, and single-Core
learning application unchanged from Paper 1 (needed to build this artifact
standalone) *plus* four new modules this paper adds:
`daim_distributed_state`, `daim_peer_protocol`, `daim_peer_transport`, and
`daim_distributed_learning_app`. A pinned, vendored copy of the DAIM-OS
specification headers is included under `vendor/DAIM-OS-v1.0.0/` for the
same reason Paper 1's artifact vendors them: so this repository still builds
even if the specification repository changes in the future.

`network/` similarly includes both the new distributed-node/gate/campaign
scripts this paper introduces *and* three files reused unmodified from
Paper 1's artifact as an explicit baseline (`daim_bridge_controller.py`,
`daim_core_bridge.py`, `packetin_latency_breakdown.py`,
`osken_reactive_baseline_controller.py`) — see "Single-Core baseline" below.

## What is in this repository

- `implementation/` — the C core (inherited from Paper 1, unmodified) plus
  four new modules: `daim_distributed_state` (host-location table with
  `origin_node_id`/`owner_epoch`/`sequence` ordering and ownership-conflict
  detection), `daim_peer_protocol` (wire format), `daim_peer_transport`
  (persistent, non-redundant peer connections and symmetric snapshot
  exchange), and `daim_distributed_learning_app` (the `host_port`-filtered
  NO_RULE handler). Unit/concurrency tests for all four, including a
  peer-count boundary test and an ownership-conflict-via-snapshot-import
  test.
- `network/` —
  - `daim_distributed_node.py`, `daim_distributed_controller.py` — the
    per-node ctypes bridge and Os-Ken controller, one process per switch.
  - `daim_synthetic_peer.py` — an independent Python reimplementation of the
    wire protocol, used to adversarially script the duplicate/stale/epoch
    gates against the real C implementation.
  - `distributed_prototype_gate.py` — the eight-gate harness (G1
    propagation, G2 duplicate, G3 stale, G4 epoch ordering, G5 node-failure
    isolation, G6 partition/reconvergence, G8 ownership conflict; G8 is
    opt-in via `--include-g8`).
  - `scaling_prototype_gate.py` — G7 (node-count scaling, N = 2..32), with
    an optional `--repetitions` flag for the statistical campaign.
  - `gate_no_exchange.py` — the no-exchange baseline (same topology, empty
    peer list).
  - `campaign_distributed.py`, `campaign_single_core.py` — the 30-repetition
    statistical-campaign wrappers for the distributed mode and the
    single-Core baseline respectively.
  - `daim_bridge_controller.py`, `daim_core_bridge.py`,
    `packetin_latency_breakdown.py`, `osken_reactive_baseline_controller.py`
    — reused unmodified from Paper 1's artifact; `campaign_single_core.py`
    imports `run_trial` from `packetin_latency_breakdown.py` directly rather
    than reimplementing its nanosecond-precision Packet-In timing capture.
- `analysis/` — `figure3_g7_scaling.py` (G7 startup, the paper's Table 7),
  `g9_final_state_time.py` (G9 final-state time, Table 4), the P3 scripts
  `p3_e1_ablation.py`, `p3_e2_scaling.py`, `p3_e3_churn.py`,
  `p3_e4_restart.py`, and `p3_e4_key_count.py` (Tables 6, 8, 11, and 12),
  and `figure3_p3_scaling.py` (Figure 3).
- `protocols/` — the pre-specified protocols with their freeze commits.
- `environment/` — the Lima/QEMU VM manifest and provisioning script.
  `daim-lab-qemu.yaml` reflects the **final** allocation (6 vCPU/10 GiB) the
  reported campaign results used; the paper's Section 6.6 documents that an
  earlier 4 vCPU/6 GiB allocation was tested and ruled out as the cause of a
  scaling failure before the real root cause (an eventlet/native-thread
  hazard, fixed in `daim_distributed_node.py`) was found -- included for
  that reason, not because more CPU was the fix.
- `results/network/distributed/` — every gate and campaign run's raw
  evidence. `DISTRIBUTED_GATE_REPORT.md` and `PAPER2_EVIDENCE_CAMPAIGN.md`
  are the original `v1.0.0`-era narrative write-ups; both are now marked
  **SUPERSEDED / PRE-FIX** at the top and kept only as a historical
  record — they were never regenerated across the `v1.1.0`/`v1.2.0` fix
  rounds, so their numbers do not match the paper. **The paper's own
  tables and Section 6 are the current results**; the table "Where each
  result in the paper comes from" under v1.5.1 names the file behind each
  of them. Neither narrative report is used. Per-run `raw_events*.jsonl` (gzip-compressed above
  2 MB -- `gunzip` or `zcat` before use), `gate_results*.json`,
  `campaign_*.json`, `scaling_summary*.{json,csv}`, and `manifest_*.json`
  files with SHA-256 checksums of their companion outputs. Failed
  repetitions (including the pre-fix 29/30 campaign run that Sections 6.3 and
  6.6 of the paper discuss) are retained, not deleted.

## Reproducing the results

1. Build and test the C layer (macOS or Linux; both are exercised in the
   paper):
   ```sh
   cd implementation
   make check      # strict build + unit/concurrency tests
   make tsan        # ThreadSanitizer build + tests
   make all         # also builds libdaim_core.so / libdaim_distributed.so
   ```
2. Provision a Mininet/OVS/Os-Ken environment. `environment/provision_ubuntu.sh`
   is the exact script used (see `environment/daim-lab-qemu.yaml` for the
   Lima VM manifest); `environment/controller_requirements.txt` pins the
   Python/Os-Ken side.
3. Run the eight-gate single-trial harness:
   ```sh
   cd network
   sudo env "PATH=$PATH" python3 distributed_prototype_gate.py --include-g8
   ```
4. Run the statistical campaigns. The commands that produced the paper's
   runs are (from `network/`):
   ```sh
   ./run_p21_postfix.sh            # v1.4.0 re-run: G1-G6 and G8, G9, G7, netem
   sudo env "PATH=$PATH" python3 gate_no_exchange.py --repetitions 30
   sudo env "PATH=$PATH" nice -n 10 python3 p3_campaign.py --out <dir>   # P3: E0-E4, 900 repetitions
   ```
   The single-Core baseline uses the corrected instrument (see "Single-Core
   baseline" below). `campaign_single_core.py` is the superseded first
   measurement and is not used for any claim. The table "Where each result
   in the paper comes from" under v1.5.1 gives the analysis command for each
   table.
   Each writes its own timestamped raw-evidence/manifest triple under
   `results/network/distributed/` (or wherever `RESULTS_DIR` resolves to
   when run from a fresh checkout -- see each script's `RESULTS_DIR`
   constant).

## Single-Core baseline

The single-Core baseline (Table 9, Section 6.5 of the paper) reuses Paper 1's
`daim_core_bridge.py` unmodified and, since v1.3.0, is measured with Paper 1's
corrected Packet-In instrument (`s56_corrected_*`, see v1.3.0 above). The earlier
measurement with `packetin_latency_breakdown.py` is retained as a superseded
record. It intentionally reuses Paper 1's single-switch/three-host topology rather
than this paper's four-switch chain; the paper's Section 8 states why.

## Data dictionary

See the paper's Sections 5-6 for the exact meaning of every field in the
JSON/JSONL outputs (e.g. `origin_node_id`, `owner_epoch`, `sequence`,
`applied_at_ns`/`learned_at_ns`, `detection_time_s`, `reconvergence_time_s`).
`DISTRIBUTED_GATE_REPORT.md` and `PAPER2_EVIDENCE_CAMPAIGN.md` in
`results/network/distributed/` narrate the original `v1.0.0` evidence and the
field meanings, but are marked **SUPERSEDED / PRE-FIX** at the top and do not
carry the paper's current numbers -- see the "What is in this repository"
section above for where the current results actually are.

## Manuscript

The manuscript itself is not included in this repository (it is not yet
published). This repository is cited by, and archives the evidence behind,
the paper referenced at the top of this file.
