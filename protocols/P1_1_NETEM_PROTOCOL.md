# P1-1: link delay and loss on the peer links (G1 and G6 under netem)

Pre-specified and frozen before execution on 2026-11-09 (this file's git commit is the freeze
point). Written before the harness code. The implementation must follow it; any deviation is
recorded in `P1_1_NETEM_RESULTS.md`, not by editing this file.

## Why

All peer TCP in G1-G9 runs over 127.0.0.1 on one VM, so G1's 0.177 ms is same-host dissemination
latency, not latency over a real link. A reviewer can fairly ask whether the mechanism still works,
and how its numbers change, when the peer links have delay and loss. This campaign adds controlled
one-way delay and random loss to the peer links only, and re-runs G1 (dissemination) and G6
(partition and reconvergence) under each condition.

## Set-up (fixed)

- Same 4-node chain, cluster bring-up, and gate code as G1-G8 (`distributed_prototype_gate.py`:
  `start_cluster`, `gate_g1`, `gate_g6`, used unchanged). A fresh Mininet/cluster per repetition;
  full teardown after. One repetition runs G1 then G6, nothing else.
- Link emulation: Linux `tc` on the loopback interface `lo`, applied **before** cluster bring-up and
  removed after teardown. A `prio` root qdisc sends only TCP packets whose source or destination port
  is in 16800-16807 (u32 match, mask 0xfff8; the peer listen ports are 16801-16804) to a band with a
  `netem` qdisc. Everything else on `lo`, including the OpenFlow channels (ports 16701-16704), and
  the Mininet data plane (veth links, not `lo`) is untouched.
- On loopback both directions of a connection leave through `lo`, so netem applies the delay and the
  loss once per direction: one-way delay = d, round-trip time = 2d.
- Conditions (8): one-way delay d in {0, 5, 20, 50} ms × random loss in {0, 1}% per packet per
  direction. d = 0 with 0% loss is the control (netem attached, no impairment).
- Evidence per repetition: `tc -s qdisc show dev lo` and `tc filter show dev lo` captured while the
  cluster is running (after G6), so packet and drop counts show the netem band was actually used.

## Repetitions and order

- 30 blocks. Each block runs the 8 conditions once, in an order shuffled per block with
  `random.Random(20260810 + block)`. 240 repetitions in total, run sequentially, one at a time, at low
  priority (`nice -n 10`), in one VM (`daim-lab-qemu`). Each repetition writes its own evidence files
  (checkpoint); each is limited to 300 s (`timeout`), and a timed-out repetition counts as failed and
  is retained.
- Up to 3 smoke runs before the campaign, to debug the harness only. They are retained, labeled
  `smoke`, and not used for any claim. If the harness changes after the campaign starts, the campaign
  restarts in a new directory and the partial campaign is retained.

## Metrics

- **G1 dissemination latency** (unchanged definition: receiver apply time minus origin learn time,
  same host clock). Primary unit: each repetition's median over its apply events. Per condition:
  median, p95, maximum, and bootstrap 95% CI on the median (2000 resamples, seed 20260810) of the 30
  per-repetition medians. Also reported, descriptively: the pooled per-event p95 and maximum per
  condition (to show loss-induced retransmission tails), and the number of apply events per
  repetition.
- **G6 detection time** and **G6 reconvergence time** (unchanged definitions, §5.2 of the
  manuscript): median, p95, maximum, bootstrap 95% CI per condition.
- **Pass rates** of G1 and G6 per condition (unchanged pass criteria).

## Predictions (pre-specified; any failure is reported as failed)

- **P1:** G1 and G6 pass in 30/30 repetitions in every one of the 8 conditions.
- **P2:** In every condition, the median of the per-repetition G1 medians, minus d, lies between 0
  and 1.0 ms. (Each receiver has one direct connection to the origin, `TCP_NODELAY` is set, and the
  base same-host cost is about 0.2 ms; 1% loss should move the tail, not the median.)
- **P3:** In every condition, the median G6 detection time lies between 3.0 and 3.6 s (detection is
  set by `TCP_USER_TIMEOUT` = 3000 ms, not by link delay).
- **P4:** In every condition, the median G6 reconvergence time is at most 2.0 s.

## Scope of the conclusion

Delay and loss are emulated by netem on loopback, symmetric, with no jitter, reordering, bandwidth
limit, or correlated loss, on 4 nodes in one VM. This tests how the protocol behaves with link delay
and random loss; it is not a measurement over physical links or a wide-area network.
