# Test-only NAT relay: fixes the WSL-mirrored-networking reply path.
# Emulator traffic arrives with source 192.168.31.10:port (the qemu slirp socket).
# WSL cannot reply there because that address is looped locally inside WSL.
# The same qemu socket is reachable through 127.0.0.1:port, so replies are rewritten.
import socket
import sys

listen = int(sys.argv[1])
upstream_host = sys.argv[2]
upstream_port = int(sys.argv[3])
loopback_fix = (sys.argv[4] == "1") if len(sys.argv) > 4 else True

s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("0.0.0.0", listen))
s.settimeout(2)
upstream = (upstream_host, upstream_port)
print(f"relay 0.0.0.0:{listen} -> {upstream_host}:{upstream_port} loopfix={loopback_fix}", flush=True)

client = None
while True:
    try:
        data, addr = s.recvfrom(65535)
    except socket.timeout:
        continue
    if addr[1] == upstream_port and addr[0] in (upstream_host, "127.0.0.1", "192.168.31.10"):
        if client:
            dest = ("127.0.0.1", client[1]) if loopback_fix else client
            s.sendto(data, dest)
            print(f"upstream reply -> {dest}", flush=True)
    else:
        client = addr
        print(f"client {addr} -> upstream ({len(data)}b)", flush=True)
        s.sendto(data, upstream)
