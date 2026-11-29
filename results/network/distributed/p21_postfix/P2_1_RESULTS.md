# P2-1 results: post-fix confirmation of every distributed campaign (transport v1.4.0)

Protocol: `P2_1_POSTFIX_CONFIRMATION_PROTOCOL.md`, pre-specified and frozen before execution (commit
2e94ea6). Run: 2026-11-29, 20:29:53-23:25:35 UTC, one script (`network/run_p21_postfix.sh`), VM
`daim-lab-qemu`, kernel 6.8.0-142-generic aarch64, sequential, `nice -n 10`, fresh cluster per
repetition. Run record: `results/network/distributed/p21_postfix/run_20261129T202953Z/`
(progress, stdout of each stage, `harness_sha256.txt`, `uname.txt`).

## Deviations from the protocol

None. Every stage exited 0. No repetition ended in an infrastructure failure, so none was re-run.
The harness files have the same SHA-256 as in tag v1.3.1 (checked file by file for the ten Python
and shell files listed in `harness_sha256.txt`); only the C library differs
(`libdaim_distributed.so`, SHA-256 7f34b8e0..., built in the VM from the fixed transport).

## Result files

| Stage | Files |
|---|---|
| G1-G6, G8 | `campaign_distributed_20261129T202953Z.json`, `campaign_distributed_raw_20261129T202953Z.json`, 30 `gate_results_*.json` |
| G9 | `g9/campaign_20261129T204725Z/` (30 x result, raw events, manifest) |
| G7 | `scaling_campaign_g7_20261129T205502Z.json`, `scaling_summary_g7_20261129T205502Z.{json,csv}` |
| Netem | `p11_netem/campaign_20261129T213612Z/` (240 x result, raw events, manifest; `harness_sha256.txt`) |

## Predictions

| Prediction | Outcome |
|---|---|
| Q1: G1-G6 and G8 pass 30/30; unrelated ping 2/2 in 30/30 in G5 and G8 | **Held.** Every gate 30/30. Ping 2 of 2 in 30/30 for G5 and for G8. |
| Q2: G7 passes 30/30 at every N; connection events = N(N-1) in every repetition | **Held.** 150/150; connection events equal N(N-1) in all 150. |
| Q3: G9 C1-C4 (with D1) 30/30; generator loss 0; catch-up median <= 1.5 s, max <= 5 s | **Held.** C1, C2, C3, C4 (D1) 30/30; loss 0 in 30/30; catch-up median 0.262 s, max 0.347 s. C4 exactly as frozen 0/30 (self-origin rejections only, median 17, max 69), as in v1.3. |
| Q4: the four P1-1 predictions unchanged (P3 expected to fail at d = 50) | **Failed in part.** P1 held (240/240). P2 **failed** at d = 50 ms: median of G1 medians minus d was 1.270 ms (0%) and 1.236 ms (1%), above the 1.0 ms bound (in P1-1 it held at 0.914 and 0.976 ms). P3 **failed** at d = 50 ms as expected (3.641 and 3.640 s). P4 held (<= 0.229 s). |
| Q5: G1 median <= 0.30 ms; G6 detection median 3.0-3.6 s; G7 median at N = 32 <= 150 ms | **Held.** 0.173 ms; 3.290 s; 67.7 ms. |

By the reporting rule, Q1-Q3 hold, so the manuscript may say that the reported gate behavior was
reproduced on the fixed transport. Q4's P2 failure is reported as failed.

## Post-fix values next to the v1.3 values

| Metric | v1.3 (as reported) | v1.4.0 post-fix |
|---|---|---|
| G1 median of per-rep medians, ms [CI] | 0.177 [0.163, 0.201] | 0.173 [0.170, 0.179] |
| G6 detection median, s [CI] | 3.294 [3.286, 3.305] | 3.290 [3.287, 3.296] |
| G6 reconvergence median, s; reps > 0.5 s | 0.590; 15 of 30 | 0.180; 3 of 30 |
| G9 catch-up median, s; max | 0.302; 0.346 | 0.262; 0.347 |
| G9 final-state time, median (range), s | 1.443 (1.432-1.446) | 1.442 (1.433-1.447) |
| G9 skipped intermediate B at node 4, median (range) | 52 (51-53) | 52 (51-53) |
| G9 detection median, s | 3.259 | 3.260 |
| G7 convergence median, ms, N = 2/4/8/16/32 | 6.6 / 9.8 / 12.6 / 22.7 / 103.4 | 7.8 / 9.9 / 12.6 / 22.2 / 67.7 |
| G7 N = 32 max, ms | 118.0 | 89.2 |
| Netem G1 median minus d, ms, d = 0/5/20/50 (0% loss) | 0.177 / 0.193 / 0.219 / 0.914 | 0.171 / 0.175 / 0.195 / 1.270 |
| Netem G1 median minus d, ms, d = 0/5/20/50 (1% loss) | 0.176 / 0.187 / 0.215 / 0.976 | 0.169 / 0.171 / 0.199 / 1.236 |
| Netem G6 detection median, s, d = 0/5/20/50 (0% loss) | 3.286 / 3.355 / 3.446 / 3.632 | 3.292 / 3.357 / 3.447 / 3.641 |
| Netem G6 reconvergence reps > 0.5 s, d = 0 (0% / 1%) | 14 / 13 | 13 / 12 |

G9 final-state time is computed by `analysis/g9_final_state_time.py` (time at which node 4 applied
the final record of every one of the 81 stream keys, from `applied_at_ns`, minus the healing mark).
On the v1.3 campaign (`g9/campaign_20261109T071843Z`) it gives median 1.443 s, range 1.432-1.446 s,
the values in Table 4. G7 rows come from `analysis/figure3_g7_scaling.py` (bootstrap seed 20260809);
on the August summary it reproduces Table 6 exactly.

## Observations not covered by the predictions

- **G7 at N = 32 was faster:** median 67.7 ms against 103.4 ms (CIs [65.0, 70.2] and [101.0,
  106.1] ms); N = 2-16 were close to v1.3. The August campaign ran on kernel 6.8.0-136 with
  transport v1.3; this one on 6.8.0-142 with v1.4.0. The two changes are confounded, so the
  difference is not attributed to either.
- **G6 reconvergence near 1 s varies between campaigns:** 15 of 30 in August (v1.3), 8 of 30 in the
  P1-2 ping re-check (2026-11-29, v1.3.1 library, same kernel as here), and 3 of 30 here. The netem
  control (d = 0) gave 13-14 of 30 in P1-1 and 12-13 of 30 here. The split is therefore not stable
  across campaigns, and this run does not show that the fix changed it.
- **The d = 50 ms excess rose:** 0.91-0.98 ms in P1-1 and 1.24-1.27 ms here, with overlapping
  intervals at the lower end (P1-1 d = 50, 0%: [50.802, 51.044] ms; here [50.994, 51.452] ms). Up to
  d = 20 ms the excess was 0.17-0.20 ms, as before. The fix adds no work to the send path (it changes
  only when a connection becomes eligible), and this campaign does not explain the rise.
