import socket, sys, time
# udpblast.py: receiver mode counts packets; sender mode floods fixed-rate
# recv: udpblast.py recv PORT SECONDS
# send: udpblast.py send HOST PORT RATE_MBPS SECONDS
mode = sys.argv[1]
if mode == "recv":
    port, secs = int(sys.argv[2]), float(sys.argv[3])
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("0.0.0.0", port))
    s.settimeout(2)
    end = time.monotonic() + secs
    total = cnt = 0
    while time.monotonic() < end:
        try:
            data, _ = s.recvfrom(65535)
            total += len(data); cnt += 1
        except socket.timeout:
            pass
    print(f"recv: {cnt} pkts, {total*8/secs/1e6:.2f} Mbps")
else:
    host, port, mbps, secs = sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    payload = bytes(1200)
    end = time.monotonic() + secs
    interval = len(payload)*8/(mbps*1e6)
    cnt = 0
    nxt = time.monotonic()
    while time.monotonic() < end:
        s.sendto(payload, (host, port))
        cnt += 1
        nxt += interval
        d = nxt - time.monotonic()
        if d > 0: time.sleep(d)
    print(f"sent {cnt}")
