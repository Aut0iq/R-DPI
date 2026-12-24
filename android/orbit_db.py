"""Pack DB-IP City Lite CSV and the provider's geofeed for offline IPv4 lookup.

python android/orbit_db.py dbip-city-lite-YYYY-MM.csv.gz geofeed-mm.csv
See app/src/main/assets/orbit/NOTICE.txt for sources and attribution.
"""
import csv
import gzip
import ipaddress
from pathlib import Path
import socket
import struct
import sys
import zlib

output = Path(__file__).parent / "app/src/main/assets/orbit"
output.mkdir(parents=True, exist_ok=True)
# City centres for provider-confirmed sites. Other ranges retain DB-IP estimates.
cities = {("RU", "Moscow"): (55.752, 37.618), ("FI", "Helsinki"): (60.170, 24.935)}
fixes = set()
with open(sys.argv[2], encoding="utf-8-sig") as src:
    for row in csv.reader(src):
        if not row or row[0].startswith("#") or ":" in row[0]:
            continue
        city = (row[1], row[3])
        if city in cities:
            subnet = ipaddress.IPv4Network(row[0])
            fixes.add((int(subnet.network_address), int(subnet.broadcast_address), row[1], *cities[city]))

def records():
    with gzip.open(sys.argv[1], "rt", encoding="utf-8") as src:
        last = -1
        for start, end, _, country, _, _, lat, lon in csv.reader(src):
            if ":" in start:
                break
            lo, hi = [int.from_bytes(socket.inet_pton(socket.AF_INET, a), "big") for a in (start, end)]
            assert lo == last + 1 and hi >= lo
            yield lo, hi, country, float(lat), float(lon)
            last = hi
        assert last == 0xffffffff

def adjusted():
    remaining = iter(sorted(fixes))
    fix = next(remaining, None)
    for lo, hi, *place in records():
        while fix and fix[0] <= hi:
            if lo < fix[0]:
                yield lo, *place
            yield max(lo, fix[0]), *fix[2:]
            lo = fix[1] + 1
            if lo > hi + 1:
                break
            fix = next(remaining, None)
        if lo <= hi:
            yield lo, *place

def blocks():
    # 1024 fixed-sized entries per block. The last address is implicit.
    last, buf = None, bytearray()
    for start, cc, lat, lon in adjusted():
        value = struct.pack(">2shh", cc.encode("ascii"), round(lat * 100), round(lon * 100))
        if last == value:
            continue
        last = value
        if not buf:
            first = start
        buf.extend(struct.pack(">I", start))
        buf.extend(value)
        if len(buf) == 10240:
            yield first, zlib.compress(buf, 9)
            buf.clear()
    if buf:
        yield first, zlib.compress(buf, 9)

index = bytearray()
body = bytearray()
for ip, data in blocks():
    index.extend(struct.pack(">II", ip, len(body)))
    body.extend(data)
(output / "cities.idx").write_bytes(index)
(output / "cities.orbit").write_bytes(body)
print("Bytes", len(index), len(body), "provider ranges", len(fixes))
