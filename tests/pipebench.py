"""Tiny TCP throughput probe: receiver mode or sender mode.

receiver: python3 pipebench.py recv <port>     — accepts one connection, drains, reports
sender:   python3 pipebench.py send <host> <port> <megabytes>
"""
import socket
import sys
import time


def recv(port):
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", int(port)))
    srv.listen(1)
    conn, addr = srv.accept()
    total = 0
    started = time.time()
    while True:
        data = conn.recv(1 << 16)
        if not data:
            break
        total += len(data)
    dt = time.time() - started
    print(f"received {total / 1e6:.1f} MB in {dt:.1f}s = {total * 8 / dt / 1e6:.2f} Mbps", flush=True)


def send(host, port, mb):
    sock = socket.create_connection((host, int(port)), timeout=10)
    chunk = b"x" * (1 << 16)
    left = int(mb) << 20
    started = time.time()
    while left > 0:
        piece = chunk if left >= len(chunk) else chunk[:left]
        sock.sendall(piece)
        left -= len(piece)
    sock.close()
    dt = time.time() - started
    print(f"sent {mb} MB in {dt:.1f}s = {int(mb) * 8 / dt:.2f} Mbps", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "recv":
        recv(sys.argv[2])
    else:
        send(sys.argv[2], sys.argv[3], sys.argv[4])
