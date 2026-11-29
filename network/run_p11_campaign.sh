#!/usr/bin/env bash
# P1-1 netem campaign: 30 blocks x 8 conditions (shuffled per block, seed 20260810+block),
# sequential, low priority, 300 s limit per repetition. Resumable: an existing result file is kept.
# Usage: run_p11_campaign.sh [existing_campaign_dir]
set -u
cd "$(dirname "$0")"
if [ $# -ge 1 ]; then OUT="$1"; else
  OUT="../results/network/distributed/p11_netem/campaign_$(date -u +%Y%m%dT%H%M%SZ)"; fi
mkdir -p "$OUT"
[ -f "$OUT/harness_sha256.txt" ] || sha256sum netem_gate_p11.py run_p11_campaign.sh distributed_prototype_gate.py \
  daim_distributed_node.py daim_distributed_controller.py ../implementation/build/libdaim_distributed.so > "$OUT/harness_sha256.txt"
[ -f "$OUT/uname.txt" ] || uname -a > "$OUT/uname.txt"
python3 - > "$OUT/schedule.txt" <<'EOF'
import random
conds = [(d, l) for d in (0, 5, 20, 50) for l in (0, 1)]
rep = 0
for block in range(1, 31):
    order = conds[:]
    random.Random(20260810 + block).shuffle(order)
    for d, l in order:
        rep += 1
        print(block, rep, d, l)
EOF
while read -r block rep d l; do
  stem=$(printf "p11_campaign_rep%03d_d%s_l%s" "$rep" "$d" "$l")
  [ -f "$OUT/${stem}_result.json" ] && continue
  sudo timeout 300 nice -n 10 python3 netem_gate_p11.py --out "$OUT" --label campaign \
    --block "$block" --rep "$rep" --delay-ms "$d" --loss-pct "$l" 2>&1 | tail -1
  if [ ! -f "$OUT/${stem}_result.json" ]; then
    echo "{\"rep\": $rep, \"block\": $block, \"delay_ms\": $d, \"loss_pct\": $l, \"pass\": false, \"fatal_error\": {\"type\": \"Timeout\", \"message\": \"no result within 300 s\"}}" \
      | sudo tee "$OUT/${stem}_result.json" >/dev/null
    sudo tc qdisc del dev lo root 2>/dev/null; sudo mn -c >/dev/null 2>&1
  fi
done < "$OUT/schedule.txt"
echo "CAMPAIGN_DONE $OUT"
