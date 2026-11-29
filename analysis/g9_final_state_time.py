#!/usr/bin/env python3
"""G9 final-state time (manuscript Table 4).

For each repetition of a G9 campaign, the final-state time is the moment node 4 applied the final
record of every one of the 81 stream keys (80 A keys and key B), taken from `applied_at_ns`, minus
the healing mark recorded in the result file. Only `new` and `updated` applies change state.

Usage: python3 analysis/g9_final_state_time.py results/network/distributed/g9/campaign_<TS>
"""
import glob
import json
import statistics
import sys

STREAM_MACS = {f"02:a9:00:00:00:{i:02x}" for i in range(1, 81)} | {"02:b9:00:00:00:01"}
TARGET = "node4"


def final_state_time(raw_path, result_path):
    heal = json.load(open(result_path))["marks"]["heal"]
    applied = []
    with open(raw_path) as fh:
        for line in fh:
            e = json.loads(line)
            if (e.get("source") == TARGET and e.get("event") == "apply"
                    and e.get("result") in ("new", "updated") and e.get("mac") in STREAM_MACS):
                applied.append(e)
    applied.sort(key=lambda e: e["recorded_monotonic_s"])
    final = {}
    for e in applied:
        final[e["mac"]] = (e["owner_epoch"], e["sequence"])
    if set(final) != STREAM_MACS:
        raise SystemExit(f"{raw_path}: node 4 holds {len(final)} of {len(STREAM_MACS)} stream keys")
    reached = [min(e["applied_at_ns"] for e in applied
                   if e["mac"] == mac and (e["owner_epoch"], e["sequence"]) == rec) / 1e9
               for mac, rec in final.items()]
    return max(reached) - heal


def main():
    campaign = sys.argv[1]
    times = []
    for raw in sorted(glob.glob(f"{campaign}/g9_campaign_rep*_raw_events.jsonl")):
        t = final_state_time(raw, raw.replace("_raw_events.jsonl", "_result.json"))
        times.append(t)
        print(f"{raw.rsplit('/', 1)[-1]}: {t:.3f} s")
    print(f"n={len(times)} median={statistics.median(times):.3f} s "
          f"min={min(times):.3f} s max={max(times):.3f} s")


if __name__ == "__main__":
    main()
