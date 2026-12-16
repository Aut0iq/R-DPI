import socket
import sys

port = int(sys.argv[1]) if len(sys.argv) > 1 else 41098
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("0.0.0.0", port))
s.settimeout(8)
print(f"windows listening 0.0.0.0:{port}", flush=True)
try:
    data, addr = s.recvfrom(256)
    print(f"got {data} from {addr}", flush=True)
except socket.timeout:
    print("timeout: nothing received", flush=True)
