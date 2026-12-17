# Test-only pcap analysis: directions, sizes, rates of cascade UDP frames.
import struct
import sys
from collections import Counter

def parse(path):
    data = open(path, "rb").read()
    if len(data) < 24:
        return []
    # pcap global header; assume ethernet or linux cooked — detect via linktype
    magic = struct.unpack("<I", data[:4])[0]
    nano = magic in (0xA1B23C4D,)
    linktype = struct.unpack("<I", data[20:24])[0]
    offset = 24
    packets = []
    while offset + 16 <= len(data):
        ts_sec, ts_frac, incl, orig = struct.unpack("<IIII", data[offset:offset + 16])
        offset += 16
        pkt = data[offset:offset + incl]
        offset += incl
        ts = ts_sec + ts_frac / (1e9 if nano else 1e6)
        packets.append((ts, pkt, linktype))
    return packets

def udp_info(pkt, linktype):
    # linux cooked v1/v2 or raw IP or ethernet — find IP header start heuristically
    for start in (0, 14, 16, 20):
        if len(pkt) > start + 20 and pkt[start] >> 4 == 4:
            ihl = (pkt[start] & 0xF) * 4
            if pkt[start + 9] != 17:
                return None
            src = ".".join(map(str, pkt[start + 12:start + 16]))
            dst = ".".join(map(str, pkt[start + 16:start + 20]))
            total = struct.unpack(">H", pkt[start + 2:start + 4])[0]
            ulen = struct.unpack(">H", pkt[start + ihl + 4:start + ihl + 6])[0]
            return src, dst, ulen - 8
    return None

for path, label in ((r"F:\Proto\.build\ru.cap", "RU"), (r"F:\Proto\.build\fi.cap", "FI")):
    packets = parse(path)
    if not packets:
        print(label, "no packets parsed")
        continue
    dirs = Counter()
    sizes = Counter()
    t0, t1 = packets[0][0], packets[-1][0]
    for ts, pkt, lt in packets:
        info = udp_info(pkt, lt)
        if not info:
            continue
        src, dst, ulen = info
        key = f"{src} -> {dst}"
        dirs[key] += 1
        sizes[ulen] += 1
    dur = t1 - t0
    print(f"{label}: {len(packets)} packets over {dur:.0f}s")
    for k, v in dirs.most_common(4):
        print(f"  {k}: {v}")
    top = sorted(sizes.items())[:3]
    big = sum(v for s, v in sizes.items() if s > 1000)
    small = sum(v for s, v in sizes.items() if s <= 200)
    print(f"  sizes: small(<=200)={small} big(>1000)={big} distinct={len(sizes)}")
