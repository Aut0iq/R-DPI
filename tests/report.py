"""Build the morning comparison report: night matrix vs the six references.

References (measured 2026-12-18 morning, Mbps down/up):
  wifi:  tls 33.7/20.9   tcp 42.5/30.9   udp 0.59/0.19
  mobile: tls 9.27/2.05  tcp 15.1/0.46   udp 0.65/0.24

Reads harvest.csv, picks the best completed row per network-mode
(best = max download), prints a markdown table and writes report.md.

Usage: python report.py
"""
import csv
import io
import os
import sys

ROOT = r"F:\Proto\.build\night"
REFS = {
    ("wifi", "tls"): (33.7, 20.9),
    ("wifi", "tcp"): (42.5, 30.9),
    ("wifi", "udp"): (0.59, 0.19),
    ("mobile", "tls"): (9.27, 2.05),
    ("mobile", "tcp"): (15.1, 0.46),
    ("mobile", "udp"): (0.65, 0.24),
}


def num(s):
    try:
        return float(str(s).replace(",", "."))
    except Exception:
        return None


def main():
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    rows = list(csv.DictReader(open(os.path.join(ROOT, "harvest.csv"), encoding="utf-8")))
    best = {}
    counts = {}
    for r in rows:
        key = (r["network"], r["mode"])
        counts[key] = counts.get(key, 0) + 1
        if r["status"] != "done":
            continue
        d = num(r["down"])
        if d is None:
            continue
        if key not in best or d > num(best[key]["down"]):
            best[key] = r
    lines = []
    lines.append("| сеть | режим | референс ↓/↑ | ночь лучшее ↓/↑ | замеров | статус |")
    lines.append("|---|---|---|---|---|---|")
    for (net, mode), (rd, ru) in sorted(REFS.items()):
        key = (net, mode)
        b = best.get(key)
        n = counts.get(key, 0)
        if b:
            night = f"{b['down']}/{b['up']}"
            status = f"ping {b['ping']}"
        else:
            night = "—"
            status = "нет завершённого замера"
        lines.append(f"| {net} | {mode} | {rd}/{ru} | {night} | {n} | {status} |")
    # direct rows summary
    directs = [r for r in rows if r["mode"] == "direct"]
    done_d = [r for r in directs if r["status"] == "done"]
    err_d = [r for r in directs if r["status"] == "error-dialog"]
    lines.append("")
    lines.append(f"Прямые замеры без VPN: завершено {len(done_d)}, ошибок {len(err_d)} из {len(directs)}")
    for r in done_d:
        lines.append(f"  direct {r['network']} {r['cycle']}: {r['down']}/{r['up']} ping {r['ping']}")
    text = "\n".join(lines)
    out.write(text + "\n")
    with open(os.path.join(ROOT, "report.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")


if __name__ == "__main__":
    main()
