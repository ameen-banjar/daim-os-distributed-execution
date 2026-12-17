#!/usr/bin/env python3
"""P3 E4 (G10): which of the restarted origin's pre-restart keys each node holds at the end.

Before the kill, h2 sends 20 frames with distinct source MACs 02:d1:* (plus the test key X), all
learned by node 2. This script reads the last `table_dump` event of every node in every G10
repetition and counts the origin-2 records whose MAC starts with 02:d1:. It reads the archived
logs and changes nothing. Added in v1.5.1; no data or system code changed.

Usage: python3 analysis/p3_e4_key_count.py results/network/distributed/p3/campaign_<TS>
"""
import collections
import glob
import gzip
import json
import os
import sys

PREFIX = "02:d1:"
NODES = ("node1", "node2", "node3", "node4")


def last_dumps(path):
    dumps = {}
    with gzip.open(path, "rt") as fh:
        for line in fh:
            event = json.loads(line)
            if event.get("event") == "table_dump":
                dumps[event["source"]] = event
    return dumps


def main():
    root = os.path.join(sys.argv[1], "E4")
    files = sorted(glob.glob(os.path.join(root, "g10_R*_campaign_rep*_raw_events.jsonl.gz")))
    if not files:
        sys.exit(f"no G10 raw event files under {root}")
    counts = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    for path in files:
        mode = os.path.basename(path).split("_")[1]
        dumps = last_dumps(path)
        for node in NODES:
            entries = dumps[node]["entries"] if node in dumps else []
            held = sum(1 for e in entries if e["origin_node_id"] == 2 and e["mac"].startswith(PREFIX))
            counts[mode][node][held] += 1
    for mode in sorted(counts):
        cells = []
        for node in NODES:
            dist = ", ".join(f"{k}/20 in {v}" for k, v in sorted(counts[mode][node].items(), reverse=True))
            cells.append(f"{node}: {dist}")
        print(f"{mode}: " + "; ".join(cells))


if __name__ == "__main__":
    main()
