import socket, sys, time
mode = sys.argv[1]
if mode == 'recv':
    port = int(sys.argv[2])
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(('0.0.0.0', port))
    s.settimeout(6)
    total = cnt = 0
    try:
        while True:
            data, _ = s.recvfrom(2048)
            total += len(data); cnt += 1
    except socket.timeout:
        pass
    print(f'port {port}: got {cnt} pkts {total} bytes', flush=True)
else:
    host, port, rate_mb = sys.argv[2], int(sys.argv[3]), float(sys.argv[4])
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    payload = bytes(1280)
    per_sec = rate_mb * 1e6 / 1280.0
    burst = max(1, int(per_sec / 100))
    period = burst / per_sec
    end = time.time() + 5
    cnt = 0
    nxt = time.time()
    while time.time() < end:
        for _ in range(burst):
            s.sendto(payload, (host, port))
            cnt += 1
        nxt += period
        d = nxt - time.time()
        if d > 0:
            time.sleep(d)
    print(f'sent {cnt}', flush=True)
