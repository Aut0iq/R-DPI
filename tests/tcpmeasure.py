import socket, sys, time
host, port, secs = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
s = socket.create_connection((host, port), timeout=10)
s.settimeout(5)
total = 0
start = time.time()
try:
    while time.time() - start < secs:
        chunk = s.recv(65536)
        if not chunk:
            break
        total += len(chunk)
except socket.timeout:
    pass
dt = time.time() - start
print(f'{total/dt/1e6:.2f} MB/s ({total} bytes in {dt:.1f}s)')
