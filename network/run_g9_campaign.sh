#!/usr/bin/env bash
# G9 campaign: 30 sequential repetitions, fresh process and cluster each, low priority.
set -u
cd "$(dirname "$0")"
TS=$(date -u +%Y%m%dT%H%M%SZ)
OUT="../results/network/distributed/g9/campaign_$TS"
mkdir -p "$OUT"
sha256sum churn_gate_g9.py distributed_prototype_gate.py daim_distributed_node.py daim_distributed_controller.py ../implementation/build/libdaim_distributed.so > "$OUT/harness_sha256.txt"
uname -a > "$OUT/uname.txt"
for rep in $(seq 1 30); do
  sudo nice -n 10 python3 churn_gate_g9.py --out "$OUT" --label campaign --rep "$rep" 2>&1 | tail -1
done
echo "CAMPAIGN_DONE $OUT"
