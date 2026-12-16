# Test-only AF_PACKET sniffer: count UDP datagrams to a port, both directions.
import socket
import struct
import sys
import time

port = int(sys.argv[1])
seconds = int(sys.argv[2]) if len(sys.argv) > 2 else 8

s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
s.settimeout(1)
end = time.time() + seconds
counts = {}
while time.time() < end:
    try:
        frame = s.recv(65535)
    except socket.timeout:
        continue
    if len(frame) < 42 or frame[12:14] != b"\x08\x00":
        continue
    ihl = (frame[14] & 0x0F) * 4
    if frame[23] != 17:
        continue
    src = socket.inet_ntoa(frame[26:30])
    dst = socket.inet_ntoa(frame[30:34])
    off = 14 + ihl
    sport, dport = struct.unpack("!HH", frame[off:off + 4])
    if sport == port or dport == port:
        key = f"{src}:{sport} -> {dst}:{dport}"
        counts[key] = counts.get(key, 0) + 1
for key, n in sorted(counts.items()):
    print(f"{n:5d}  {key}", flush=True)
print("sniff done", flush=True)
