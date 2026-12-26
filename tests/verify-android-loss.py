"""Recalculate the Android 0.4.20 loss report from timings, without network access."""
import json
import math
from pathlib import Path
from statistics import median

path = Path(__file__).with_name("android-loss-0.4.20.jsonl")
groups = {}
seen = set()
total = missing = 0
for line in path.read_text(encoding="utf-8").splitlines():
    row = json.loads(line)
    key = row["series"], row["seed"], row["variant"]
    assert key not in seen, key
    seen.add(key)
    assert row["algorithm"] == {"before": "cubic", "after": "bbr"}[row["variant"]]
    values = sorted(x for x in row["rtt_us"] if x > 0)
    assert len(row["rtt_us"]) == row["count"] == len(values) + row["missing"]
    total += row["count"]
    missing += row["missing"]
    for p in (50, 95, 99):
        quantile = values[math.ceil(p / 100 * len(values)) - 1]
        assert round(quantile / 1000, 2) == row[f"p{p}"], key
    assert round(row["bytes"] * 8000 / row["elapsed_ns"], 3) == row["mbps"], key
    group = row["series"], row["mode"], row["leg"], row["loss"], row["bytes"]
    groups.setdefault(group, {"before": {}, "after": {}})[row["variant"]][row["seed"]] = row

assert len(seen) == 32 and len(groups) == 5 and total == 1719
print(f"{len(seen)} uploads, {missing}/{total} probes missing")
for group, runs in groups.items():
    before, after = runs["before"], runs["after"]
    assert before.keys() == after.keys()
    print(*group, len(before), "pairs")
    for field in ("mbps", "p50", "p95", "p99"):
        a, b = [median(run[field] for run in side.values()) for side in (before, after)]
        print(f"  {field}: {a:g} -> {b:g} ({(b / a - 1) * 100:+.1f}%)")
