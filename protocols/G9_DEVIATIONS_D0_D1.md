# G9 deviation record (recorded before the campaign)

Protocol: `G9_CHURN_PROTOCOL.md` (frozen in commit b25c016 before the gate code was written).
Gate code: `daim-os-distributed-execution/network/churn_gate_g9.py` (artifact, new file).

## Deviations from the frozen protocol (recorded before the campaign started)

- **D0 (environment).** The artifact's compiled library is not under version control (`build/` is
  ignored). It was rebuilt inside the VM from the artifact v1.2.1 sources. The result is
  byte-identical (SHA-256 95c68f29…) to the library used by the August 2026 campaigns. Kernel
  6.8.0-142 (August: 6.8.0-136).
- **D1 (C4 definition), decided after smoke repetition 2 and before the campaign.** The frozen C4
  ("no `ownership_conflict` or `invalid` result for any A or B key at any node") did not anticipate a
  by-design classification. When node 4 reconnects, its peers' snapshots contain node 1's own
  records, which are returned to node 1, and node 1 rejects any claim to originate from itself as
  `invalid` (manuscript §4.1). Smoke repetition 2 showed only such results. Applied rule: those
  self-origin `invalid` results at the origin node are counted and reported, not failed. Any other
  `invalid`, and any `ownership_conflict` anywhere, still fails C4. **Every repetition also reports
  C4 and the overall pass exactly as frozen (`ok_as_frozen`, `pass_as_frozen`)**, and the results
  table shows both.

## Smoke runs (harness debugging only; not used for any claim)

- smoke 1: harness error (artifact library not built; see D0). No data.
- smoke 2: C1–C3 passed; C4 as frozen failed only on self-origin `invalid` at node 1 (D1). Catch-up
  0.31 s; 52 intermediate B updates skipped at node 4; generator loss 0; detection 3.26 s.

