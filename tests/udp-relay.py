# Test-only UDP relay: forwards emulator traffic from Windows loopback into WSL.
import socket
import sys
import threading
import time

listen_port = int(sys.argv[1])
target = (sys.argv[2], int(sys.argv[3]))

server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
server.bind(("127.0.0.1", listen_port))
server.settimeout(2)
print(f"relay 127.0.0.1:{listen_port} -> {target[0]}:{target[1]}", flush=True)

client = None
last = time.time()
while True:
    try:
        data, addr = server.recvfrom(65535)
    except socket.timeout:
        continue
    if addr[0] == target[0] and addr[1] == target[1]:
        if client:
            server.sendto(data, client)
    else:
        client = addr
        server.sendto(data, target)
