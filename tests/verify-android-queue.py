"""Recompute the paired Android JNI queue experiments and the separate LTE table."""

import csv
import json
import math
from pathlib import Path
from statistics import median

root = Path(__file__).resolve().parents[1]
versions = ("0.4.21", "0.4.22")
# Outer TCP algorithm, initial rate, low rate, total bytes, pairs, other arm.
series_422 = {
    "steady": ("bbr", 4, 4, 1_800_000, 2, "0.4.21"),
    "slow": ("bbr", 4, 0.6, 1_800_000, 2, "0.4.21"),
    "fast": ("bbr", 16, 1.8, 4_200_000, 2, "0.4.21"),
    "immediate": ("bbr", 16, 1.8, 4_200_000, 4, "immediate"),
    "persistent": ("bbr", 16, 1.8, 4_200_000, 4, "persistent"),
    "batch4": ("bbr", 16, 1.8, 4_200_000, 4, "batch4"),
    "cubic": ("cubic", 16, 1.8, 4_200_000, 4, "0.4.21"),
    "cubic-persistent": ("cubic", 16, 1.8, 4_200_000, 4, "cubic-persistent"),
}
series_423 = {
    "deep384": ("cubic", 16, 1.8, 4_200_000, 4, "deep384"),
    "interval8": ("cubic", 16, 1.8, 4_200_000, 4, "interval8"),
    "early": ("cubic", 16, 1.8, 4_200_000, 4, "early"),
    "early-bbr": ("bbr", 16, 1.8, 4_200_000, 4, "early-bbr"),
}


def quantile(values, percent):
    return sorted(values)[math.ceil(percent * len(values) / 100) - 1]


def phone():
    print("Physical Galaxy A55 / LTE")
    groups = {}
    with (root / "docs/android-0.4.22-lte.csv").open(encoding="utf-8") as source:
        for row in csv.DictReader(source):
            samples = [float(v) for n in range(5, 61) if (v := row[f"rtt_ms_{n}"])]
            assert len(samples) == int(row["received_5_60"])
            assert int(row["sent_5_60"]) == 56
            assert quantile(samples, 95) == float(row["p95_ms"])
            count = int(row["parallel"])
            if not count:
                print(row["version"], "unloaded p95 ms", row["p95_ms"])
                continue
            assert count == 3 and 0 <= int(row["http_200"]) <= count
            size = int(row["bytes_each"])
            if int(row["http_200"]) == count:
                rate = count * size * 8 / (1000 * int(row["all_elapsed_ms"]))
                assert round(rate, 3) == float(row["all_mbps"])
            else:
                assert not row["all_mbps"] and not row["all_elapsed_ms"]
            values = groups.setdefault((row["version"], size), {})
            assert row["sequence"] not in values
            values[row["sequence"]] = row
    assert set(groups) == {(v, size) for v in versions for size in (600_000, 1_400_000)}
    for (version, size), group in groups.items():
        rows = group.values()
        assert len(rows) == 5
        print(version, size, "bytes each, median p95 ms", median(float(r["p95_ms"]) for r in rows),
              "http200", sum(int(r["http_200"]) for r in rows),
              "replies", sum(int(r["received_5_60"]) for r in rows),
              "tun drops", sum(int(r["tun_tx_drops"]) for r in rows))
    connections = {}
    with (root / "docs/android-0.4.22-connections.csv").open(encoding="utf-8") as source:
        for row in csv.DictReader(source):
            if row["mode"] in ("full", "quick") and row["tap_to_ready_ms"]:
                key = row["version"], row["mode"]
                connections.setdefault(key, []).append(int(row["tap_to_ready_ms"]))
    assert set(connections) == {(v, mode) for v in versions for mode in ("full", "quick")}
    for key, times in connections.items():
        assert len(times) == 5
        print(*key, "median ms", median(times))


def lab(version, series):
    print("Isolated Android emulator / JNI", version)
    groups = {}
    missing = total = 0
    path = root / f"tests/android-queue-{version}.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        name = row["series"]
        algo, rate, dip, size, _, other = series[name]
        assert row["mode"] == "tls" and row["algorithm"] == algo
        assert (row["rate_mbps"], row["dip_mbps"], row["bytes"]) == (rate, dip, size)
        assert row["variant"] in (version, other)
        assert row["leg"] == "first" and float(row["loss"]) == 0.25
        assert len(row["finished_ns"]) == 3
        assert 0 < min(row["finished_ns"]) <= max(row["finished_ns"]) <= row["elapsed_ns"]
        assert all(t == -1 or t > 0 for t in row["rtt_us"])
        for field in ("netem_tx", "netem_rx"):
            sent, dropped = row[field]
            assert sent > 0 and dropped >= 0
        counters = {"0.4.21": 0, "0.4.22": 9, "batch4": 9}
        assert len(row["native"]) == counters.get(row["variant"], 10)
        speed = 8000 * size / row["elapsed_ns"]
        assert row["mbps"] == round(speed, 3)
        # Aggregate from the raw times rather than the rounded display fields.
        row["mbps"] = speed
        samples = [us for us in row["rtt_us"] if us > 0]
        assert len(row["rtt_us"]) == row["count"] == len(samples) + row["missing"]
        for p in (50, 95, 99):
            duration = quantile(samples, p) / 1000
            assert round(duration, 2) == row[f"p{p}"]
            row[f"p{p}"] = duration
        total += row["count"]
        missing += row["missing"]
        paired = groups.setdefault(name, {}).setdefault(row["variant"], {})
        assert row["seed"] not in paired
        paired[row["seed"]] = row

    assert groups.keys() == series.keys()
    for group, variants in groups.items():
        algo, rate, dip, size, pairs, other = series[group]
        left, right = (other, version) if other == "0.4.21" else (version, other)
        before, after = variants[left], variants[right]
        assert len(before) == pairs and before.keys() == after.keys()
        print(group, algo, rate, dip, size, pairs, "pairs,", left, "vs", right)
        for field in ("p50", "p95", "mbps"):
            a, b = [median(r[field] for r in arm.values()) for arm in (before, after)]
            lower = sum(after[s][field] < before[s][field] for s in before)
            print(f"  {field}: {a:.3f} -> {b:.3f} ({(b / a - 1) * 100:+.1f}%), lower in {lower}/{pairs}")
        for name, arm in [(left, before), (right, after)]:
            netem = sum(r["netem_tx"][1] for r in arm.values())
            aggregate = 8000 * pairs * size / sum(r["elapsed_ns"] for r in arm.values())
            print(f"  {name}: aggregate {aggregate:.3f} Mbps, netem TX drops {netem}, bridge drops",
                  sum(r["bridge_drops"] for r in arm.values()), "missing",
                  sum(r["missing"] for r in arm.values()), "out of",
                  sum(r["count"] for r in arm.values()))
            if len(next(iter(arm.values()))["native"]) == 10:
                counters = [r["native"] for r in arm.values()]
                wait = sum(c[2] for c in counters)
                count = sum(c[1] for c in counters)
                print("    app queue drops", sum(c[9] for c in counters),
                      "full events", sum(c[0] for c in counters),
                      "mean wait ms", round(wait / count / 1000, 2) if count else None)
    print("Missing probes", missing, "out of", total)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable measurement checks")
    phone()
    lab("0.4.22", series_422)
    lab("0.4.23", series_423)
