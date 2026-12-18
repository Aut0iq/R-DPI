src = open('/mnt/f/Proto/tests/linux-netns.sh').read()

# 1. netem bottleneck right after the DROP_FRAG block
anchor = '''for ns in c x; do
    ip -n "$ns" tuntap add dev proto0 mode tun'''
assert anchor in src
src = src.replace(anchor, '''# bottleneck: 10mbit both directions on the R-X link
ip netns exec r tc qdisc add dev r1 root netem rate 10mbit
ip netns exec x tc qdisc add dev x0 root netem rate 10mbit

for ns in c x; do
    ip -n "$ns" tuntap add dev proto0 mode tun''')

# 1b. receiver: strip the UDP echo block entirely (measurement is TCP-only)
old_udp = '''with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
    sock.bind(("198.51.100.2", 9000))
    sock.settimeout(12)
    data, addr = sock.recvfrom(2048)
    want = int(os.environ.get("UDP_SIZE", "1330"))
    assert addr[0] == "198.51.100.1" and len(data) == want, (addr, len(data))
    print("observed exit:", addr[0])
    sock.sendto(data[::-1], addr)
'''
assert old_udp in src
src = src.replace(old_udp, "")

# 2. receiver: drain until EOF (no echo logic needed beyond accept)
old_recv = '''conn, peer = listener.accept()
assert peer[0] == "198.51.100.1"
with conn:
    conn.settimeout(10)
    digest = hashlib.sha256()
    while block := conn.recv(16384):
        digest.update(block)
    conn.sendall(digest.digest())
PY'''
new_recv = '''conn, peer = listener.accept()
assert peer[0] == "198.51.100.1"
with conn:
    conn.settimeout(30)
    while conn.recv(65536):
        pass
PY'''
assert old_recv in src
src = src.replace(old_recv, new_recv)

# 3. sender: replace UDP+TCP payload with a timed 8 MiB TCP transfer
old_send_start = '''data = os.urandom(int(os.environ.get("UDP_SIZE", "1330")))
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
    sock.settimeout(0.25)
    for _ in range(40):
        sock.sendto(data, ("198.51.100.2", 9000))
        try:
            response, addr = sock.recvfrom(2048)
        except TimeoutError:
            continue
        assert addr == ("198.51.100.2", 9000) and response == data[::-1]
        break
    else:
        raise RuntimeError("no response through the cascade")
data = os.urandom(256 * 1024)
with socket.create_connection(("198.51.100.2", 9001), timeout=10) as conn:
    conn.sendall(data)
    conn.shutdown(socket.SHUT_WR)
    assert conn.recv(32, socket.MSG_WAITALL) == hashlib.sha256(data).digest()
print("UDP 1330 bytes + TCP 256 KiB verified")
PY'''
new_send = '''import time

data = os.urandom(8 * 1024 * 1024)
start = time.monotonic()
with socket.create_connection(("198.51.100.2", 9001), timeout=10) as conn:
    conn.sendall(data)
    conn.shutdown(socket.SHUT_WR)
took = time.monotonic() - start
goodput = 8 * 8 / took  # mbit/s
print("inner TCP goodput: %.2f Mbit/s in %.2fs (bottleneck 10 Mbit/s)" % (goodput, took))
if goodput < 5.0:
    raise RuntimeError("COLLAPSE: only %.2f of 10 Mbit/s" % goodput)
print("CONVERGED: inner TCP self-regulates through the unreliable tunnel")
PY'''
assert old_send_start in src
src = src.replace(old_send_start, new_send)

# 4. drop the ping line and PASS banner, add measurement banner
src = src.replace('''ip netns exec c ping -4 -q -c 3 -W 2 198.51.100.2
echo "PASS: C -> R -> X -> testpeer -> X -> R -> C ${1-}"''', 'echo CCMEASURE-DONE')

open('/mnt/f/Proto/tests/linux-netns-ccmeasure.sh', 'w', newline='\n').write(src)
print('written from original harness')
