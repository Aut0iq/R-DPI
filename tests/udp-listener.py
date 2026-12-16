import socket
import sys

port = int(sys.argv[1]) if len(sys.argv) > 1 else 41099
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("0.0.0.0", port))
s.settimeout(10)
print(f"listening on 0.0.0.0:{port}", flush=True)
try:
    data, addr = s.recvfrom(256)
    s.sendto(b"pong", addr)
    print(f"got {data} from {addr}, replied", flush=True)
except socket.timeout:
    print("timeout: nothing received", flush=True)
