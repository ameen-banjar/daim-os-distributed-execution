#!/usr/bin/env bash
# P2-1 post-fix confirmation (transport v1.4.0): every distributed campaign, sequential, low priority.
set -u
cd "$(dirname "$0")"
TS=$(date -u +%Y%m%dT%H%M%SZ)
OUT="../results/network/distributed/p21_postfix/run_$TS"
mkdir -p "$OUT"
sha256sum run_p21_postfix.sh campaign_distributed.py distributed_prototype_gate.py churn_gate_g9.py run_g9_campaign.sh \
  scaling_prototype_gate.py netem_gate_p11.py run_p11_campaign.sh daim_distributed_node.py daim_distributed_controller.py \
  daim_synthetic_peer.py ../implementation/build/libdaim_distributed.so > "$OUT/harness_sha256.txt"
uname -a > "$OUT/uname.txt"
log() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$OUT/progress.txt"; }
log "start G1-G8"
sudo DAIM_CAMPAIGN_SEED=20260810 DAIM_CAMPAIGN_REPETITIONS=30 nice -n 10 python3 campaign_distributed.py > "$OUT/g1_g8_stdout.txt" 2>&1
log "G1-G8 exit $?"
./run_g9_campaign.sh > "$OUT/g9_stdout.txt" 2>&1
log "G9 exit $? $(tail -1 "$OUT/g9_stdout.txt")"
sudo nice -n 10 python3 scaling_prototype_gate.py --repetitions 30 > "$OUT/g7_stdout.txt" 2>&1
log "G7 exit $?"
./run_p11_campaign.sh > "$OUT/netem_stdout.txt" 2>&1
log "netem exit $? $(tail -1 "$OUT/netem_stdout.txt")"
log "P21_DONE"
