# Test-only: watch for ICMP from the tunnel client 10.77.0.2 in WSL.
import socket
import sys
import time

seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 8
s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
s.settimeout(1)
end = time.time() + seconds
hits = []
while time.time() < end:
    try:
        frame = s.recv(65535)
    except socket.timeout:
        continue
    if len(frame) < 42 or frame[12:14] != b"\x08\x00" or frame[23] != 1:
        continue
    src = socket.inet_ntoa(frame[26:30])
    dst = socket.inet_ntoa(frame[30:34])
    if src == "10.77.0.2" or dst == "10.77.0.2":
        key = f"icmp {src} -> {dst}"
        if key not in hits:
            hits.append(key)
for h in hits:
    print(h)
print(f"icmp sniff done: {len(hits)} flows")
