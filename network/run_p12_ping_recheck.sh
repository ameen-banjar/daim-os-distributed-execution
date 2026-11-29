#!/usr/bin/env bash
# P1-2 G5/G8 ping re-check: 30 repetitions of the distributed gate run with the corrected
# ping checker (campaign_distributed.py, base seed 20260810), sequential, low priority.
set -u
cd "$(dirname "$0")"
TS=$(date -u +%Y%m%dT%H%M%SZ)
OUT="../results/network/distributed/p12_ping_recheck/run_$TS"
mkdir -p "$OUT"
sha256sum run_p12_ping_recheck.sh campaign_distributed.py distributed_prototype_gate.py daim_distributed_node.py \
  daim_distributed_controller.py daim_synthetic_peer.py ../implementation/build/libdaim_distributed.so > "$OUT/harness_sha256.txt"
uname -a > "$OUT/uname.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/started_utc.txt"
sudo DAIM_CAMPAIGN_SEED=20260810 DAIM_CAMPAIGN_REPETITIONS=30 nice -n 10 python3 campaign_distributed.py > "$OUT/campaign_stdout.txt" 2>&1
echo "exit $?" >> "$OUT/campaign_stdout.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/finished_utc.txt"
echo "P12_DONE $OUT"
