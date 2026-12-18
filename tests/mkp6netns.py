s = open('/mnt/f/Proto/tests/linux-netns.sh').read()

# 1. v6 addressing + forwarding right after the v4 sysctl line
old = 'ip netns exec x sysctl -qw net.ipv4.ip_forward=1'
new = '''ip netns exec x sysctl -qw net.ipv4.ip_forward=1
ip netns exec x sysctl -qw net.ipv6.conf.all.forwarding=1

# IPv6 inside the tunnel: ULA derived on both ends, public-test subnet on the exit link.
ip -n c addr add fd77:9::a4d:2/64 dev proto0
ip -n x addr add fd77:9::a4d:1/64 dev proto0
ip -n x addr add 2001:db8:1::1/64 dev eth0
ip -n testpeer addr add 2001:db8:1::2/64 dev peer0
ip -n c route add 2001:db8:1::/64 dev proto0
ip -n testpeer route add fd77:9::/64 via 2001:db8:1::1 2>/dev/null || true'''
assert old in s
s = s.replace(old, new)

# 2. receiver: add v6 echo UDP and v6 TCP sink
old = '''listener = socket.socket()
listener.bind(("198.51.100.2", 9001))
listener.listen(1)
listener.settimeout(12)'''
new = '''v6echo = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
v6echo.bind(("2001:db8:1::2", 9000))
v6echo.settimeout(12)
data, addr = v6echo.recvfrom(2048)
assert addr[0] == "2001:db8:1::1", addr  # masqueraded to the exit link address
print("observed exit v6:", addr[0])
v6echo.sendto(data[::-1], addr)
v6echo.close()

listener6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
listener6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener6.bind(("2001:db8:1::2", 9002))
listener6.listen(1)
listener6.settimeout(12)

listener = socket.socket()
listener.bind(("198.51.100.2", 9001))
listener.listen(1)
listener.settimeout(12)'''
assert old in s
s = s.replace(old, new)

# 3. receiver tail: also accept the v6 TCP connection and echo digest on it
old = '''conn, peer = listener.accept()
assert peer[0] == "198.51.100.1"
with conn:
    conn.settimeout(10)
    digest = hashlib.sha256()
    while block := conn.recv(16384):
        digest.update(block)
    conn.sendall(digest.digest())
PY'''
new = '''conn6, peer6 = listener6.accept()
assert peer6[0] == "2001:db8:1::1", peer6
with conn6:
    conn6.settimeout(10)
    digest6 = hashlib.sha256()
    while block := conn6.recv(16384):
        digest6.update(block)
    conn6.sendall(digest6.digest())
listener6.close()

conn, peer = listener.accept()
assert peer[0] == "198.51.100.1"
with conn:
    conn.settimeout(10)
    digest = hashlib.sha256()
    while block := conn.recv(16384):
        digest.update(block)
    conn.sendall(digest.digest())
PY'''
assert old in s
s = s.replace(old, new)

# 4. sender: v6 UDP echo + v6 TCP transfer before the v4 tests
old = '''data = os.urandom(256 * 1024)
with socket.create_connection(("198.51.100.2", 9001), timeout=10) as conn:'''
new = '''# IPv6 through the tunnel first: UDP echo then a TCP digest exchange.
data6 = os.urandom(640)
with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as sock6:
    sock6.settimeout(0.25)
    for _ in range(40):
        sock6.sendto(data6, ("2001:db8:1::2", 9000))
        try:
            response6, addr6 = sock6.recvfrom(2048)
        except TimeoutError:
            continue
        assert addr6[:2] == ("2001:db8:1::2", 9000) and response6 == data6[::-1]
        break
    else:
        raise RuntimeError("no IPv6 response through the cascade")
data6big = os.urandom(128 * 1024)
with socket.create_connection(("2001:db8:1::2", 9002), timeout=10) as conn6:
    conn6.sendall(data6big)
    conn6.shutdown(socket.SHUT_WR)
    assert conn6.recv(32, socket.MSG_WAITALL) == hashlib.sha256(data6big).digest()
print("IPv6 UDP 640 bytes + TCP 128 KiB verified")

data = os.urandom(256 * 1024)
with socket.create_connection(("198.51.100.2", 9001), timeout=10) as conn:'''
assert old in s
s = s.replace(old, new)

open('/mnt/f/Proto/tests/linux-netns.sh', 'w', newline='\n').write(s)
print('netns v6 patched')
