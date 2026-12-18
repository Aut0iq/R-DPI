"""Harvest speedtest results from night-matrix a11y xml dumps.

For each row (network-mode per cycle folder) pick the best capture:
a completed result screen shows download and upload as the first two
numeric tokens with comma decimals. Prints a table and writes harvest.csv.

Usage: python harvest.py
"""
import csv
import io
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = r"F:\Proto\.build\night"
NUM = re.compile(r"^\d{1,5}([.,]\d{1,2})?$")


def tokens(xml_path):
    try:
        out = []
        for n in ET.parse(xml_path).iter("node"):
            if (n.get("package") or "").startswith("org.zwanoo"):
                t = (n.get("text") or "").strip()
                if t:
                    out.append(t)
        return out
    except Exception:
        return []


def parse_row(folder, network, mode):
    """Return dict with down/up/ping/etc or status."""
    best = None
    for tag in ("c", "b", "a"):
        xml = os.path.join(folder, f"{network}-{mode}-{tag}.xml")
        if not os.path.exists(xml):
            xml = os.path.join(folder, f"{network}-{mode}.xml")
            if tag != "a" or not os.path.exists(xml):
                continue
        toks = tokens(xml)
        nums = []
        for t in toks:
            t2 = t.replace(",", ".")
            # pure numbers, comma decimals allowed, but not long ids or '1 из 5'
            if re.fullmatch(r"\d{1,5}([.,]\d{1,2})?", t) and len(t) <= 6:
                nums.append(t)
        joined = " ".join(toks)
        if any("Не удалось" in t or "Ошибка" in t for t in toks):
            return {"status": "error-dialog"}
        # completion signature: first two numeric tokens both have a comma decimal
        if len(nums) >= 2 and ("," in nums[0] or "." in nums[0]) and ("," in nums[1] or "." in nums[1]):
            row = {
                "down": nums[0], "up": nums[1],
                "ping": nums[2] if len(nums) > 2 else "",
                "ldown": nums[3] if len(nums) > 3 else "",
                "lup": nums[4] if len(nums) > 4 else "",
                "jitter": nums[5] if len(nums) > 5 else "",
                "status": "done", "tag": tag,
            }
            return row
        if nums:
            best = {"status": "partial", "tag": tag, "nums": "|".join(nums[:4])}
    return best or {"status": "no-data"}


def main():
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    rows = []
    cycles = sorted(d for d in os.listdir(ROOT) if os.path.isdir(os.path.join(ROOT, d)))
    for cyc in cycles:
        folder = os.path.join(ROOT, cyc)
        seen = set()
        for f in sorted(os.listdir(folder)):
            m = re.match(r"(mobile|wifi)-(direct|udp|tcp|tls)-?[abc]?\.xml", f)
            if not m:
                continue
            key = (m.group(1), m.group(2))
            if key in seen:
                continue
            seen.add(key)
            r = parse_row(folder, *key)
            r["cycle"] = cyc
            r["network"], r["mode"] = key
            rows.append(r)
    w = csv.writer(open(os.path.join(ROOT, "harvest.csv"), "w", newline="", encoding="utf-8"))
    w.writerow(["cycle", "network", "mode", "down", "up", "ping", "ldown", "lup", "jitter", "status"])
    out.write(f"{'cycle':<12}{'net':<8}{'mode':<8}{'down':<8}{'up':<8}{'ping':<7}{'status':<12}\n")
    for r in rows:
        w.writerow([r.get("cycle"), r.get("network"), r.get("mode"), r.get("down", ""),
                    r.get("up", ""), r.get("ping", ""), r.get("ldown", ""),
                    r.get("lup", ""), r.get("jitter", ""), r.get("status")])
        out.write(f"{r['cycle']:<12}{r['network']:<8}{r['mode']:<8}{r.get('down',''):<8}"
                  f"{r.get('up',''):<8}{r.get('ping',''):<7}{r['status']:<12}\n")


if __name__ == "__main__":
    main()
