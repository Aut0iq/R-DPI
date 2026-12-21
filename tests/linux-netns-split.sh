#!/bin/sh
# Split tunneling end-to-end proof:
#   direct.example -> alias -> DIRECT path (source = client netns address)
#   tunnel.example -> alias -> TUNNEL path (source = X SNAT address)
#   AAAA emptied, DNS bypass rejected.
set -eu

if [ "${1-}" != "--isolated" ]; then
    script=$(realpath "$0")
    binary=$(realpath "${1:-$(dirname "$script")/../target/release/proto}")
    shift 2>/dev/null || true
    exec unshare --user --map-root-user --net --mount --pid --fork --mount-proc \
        sh "$script" --isolated "$binary" "$@"
fi

[ "$$" = 1 ] && [ "$(ip -o link show | wc -l)" = 1 ] || exit 1
bin=$2
shift 2 || true
mount -t tmpfs -o mode=0755 tmpfs /run
mkdir /run/netns
"$bin" init /run/keys
for ns in c r x testpeer; do
    ip netns add "$ns"
    ip -n "$ns" link set lo up
done

pair() {
    ip link add "$2" type veth peer name "$5"
    ip link set "$2" netns "$1"
    ip link set "$5" netns "$4"
    ip -n "$1" addr add "$3/30" dev "$2"
    ip -n "$4" addr add "$6/30" dev "$5"
    ip -n "$1" link set "$2" up
    ip -n "$4" link set "$5" up
}
pair c c0 10.1.0.2 r r0 10.1.0.1
pair r r1 10.2.0.1 x x0 10.2.0.2
pair x eth0 198.51.100.1 testpeer peer0 198.51.100.2

for ns in c x; do
    ip -n "$ns" tuntap add dev proto0 mode tun
    ip -n "$ns" link set dev proto0 mtu 1358 up
done
ip -n c addr add 10.77.0.2/30 dev proto0
ip -n x addr add 10.77.0.1/30 dev proto0
ip netns exec x sysctl -qw net.ipv4.ip_forward=1
ip netns exec x nft -f "$(dirname "$0")/../linux/exit.nft"

# client reaches the world through r's namespace when going DIRECT
ip -n c route add default via 10.1.0.1
ip netns exec r sysctl -qw net.ipv4.ip_forward=1

cat > /run/policy.txt <<'EOF'
default deny
tunnel tunnel.example
direct direct.example
EOF

# fake upstream: direct.example -> 10.1.0.1 (on the client physical net),
# tunnel.example -> 198.51.100.2 (behind the exit)
ip netns exec testpeer python3 -u - <<'PY' &
import socket
import struct

def question_end(wire):
    at = 12
    while wire[at] != 0:
        at += 1 + wire[at]
    return at + 5

def answer(query, ip):
    end = question_end(query)
    out = bytearray(query[:end])
    out[2] = 0x81
    out[3] = 0x80
    out[7] = 1
    out += b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 300, 4) + bytes(ip)
    return bytes(out)

def tcp_upstream():
    listener = socket.socket()
    listener.bind(("198.51.100.2", 5300))
    listener.listen()
    while True:
        conn, _ = listener.accept()
        with conn, conn.makefile("rb") as reader:
            size = int.from_bytes(reader.read(2), "big")
            response = answer(reader.read(size), [198, 51, 100, 2])
            conn.sendall(len(response).to_bytes(2, "big") + response)

import threading
threading.Thread(target=tcp_upstream, daemon=True).start()
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("198.51.100.2", 5300))
print("upstream ready", flush=True)
while True:
    data, addr = sock.recvfrom(4096)
    q = data[12:60]
    if b"direct" in q:
        sock.sendto(answer(data, [10, 1, 0, 1]), addr)
    elif b"tunnel" in q:
        truncated = bytearray(data)
        truncated[2] |= 0x82
        sock.sendto(truncated, addr)
PY

# target services: one on R (direct-visible), one on testpeer (tunnel-only)
ip netns exec r python3 -u - <<'PY' &
import socket
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("10.1.0.1", 9001))
s.listen(4)
print("direct service ready", flush=True)
while True:
    conn, peer = s.accept()
    conn.sendall(b"source=" + peer[0].encode())
    conn.close()
PY

ip netns exec testpeer python3 -u - <<'PY' &
import socket
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("198.51.100.2", 9001))
s.listen(4)
print("tunnel service ready", flush=True)
while True:
    conn, peer = s.accept()
    conn.sendall(b"source=" + peer[0].encode())
    conn.close()
PY

sleep 1
ip netns exec x "$bin" x /run/keys/x.key 10.2.0.2:41002 proto0 10.77.0.2 --dns 198.51.100.2:5300 "$@" &
ip netns exec r "$bin" r /run/keys/r.key 10.1.0.1:41001 10.2.0.2:41002 "$@" &
ip netns exec c "$bin" c /run/keys/c.key 10.1.0.1:41001 proto0 10.77.0.2 --dns 127.0.0.1:5353 --policy /run/policy.txt "$@" &

sleep 1
ip netns exec c python3 - <<'PY'
import socket
import struct

def query(name, qid, qtype=1):
    out = bytearray(struct.pack("!HHHHHH", qid, 0x0100, 1, 0, 0, 0))
    for label in name.split("."):
        out.append(len(label))
        out += label.encode()
    out += b"\x00" + struct.pack("!HH", qtype, 1)
    return bytes(out)

def ask(name, qid, qtype=1, timeout=0.4):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(query(name, qid, qtype), ("127.0.0.1", 5353))
        data, _ = sock.recvfrom(8192)
        return data
    except TimeoutError:
        return None
    finally:
        sock.close()

def alias_of(name, qid):
    for attempt in range(50):
        data = ask(name, qid + attempt)
        if data and data[7] == 1:
            # answer rdata is the last 4 bytes
            return socket.inet_ntoa(data[-4:])
    raise AssertionError("no alias answer for " + name)

da = alias_of("direct.example", 0x3000)
ta = alias_of("tunnel.example", 0x3100)
assert da.startswith("100.127."), ("direct alias", da)
assert ta.startswith("100.127."), ("tunnel alias", ta)
print(f"aliases: direct.example={da} tunnel.example={ta}")

# AAAA comes back empty, forcing the v4 policy plane
empty = None
for attempt in range(30):
    empty = ask("direct.example", 0x3200 + attempt, qtype=28)
    if empty is not None:
        break
assert empty is not None and empty[7] == 0, ("aaaa not emptied", empty and empty[6:8])
print("AAAA emptied verified")

def probe(alias):
    for attempt in range(40):
        try:
            conn = socket.create_connection((alias, 9001), timeout=0.5)
            data = conn.recv(64)
            conn.close()
            return data.decode()
        except OSError:
            continue
    raise AssertionError("no connection to " + alias)

# direct flow: the service on R must see the client netns physical address
seen = probe(da)
assert seen == "source=10.1.0.2", ("direct flow source", seen)
print("DIRECT path verified:", seen)

# tunnel flow: testpeer must see the exit SNAT address
seen = probe(ta)
assert seen == "source=198.51.100.1", ("tunnel flow source", seen)
print("TUNNEL path verified:", seen)

# DNS bypass: a direct query to the upstream resolver must be rejected
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.settimeout(0.6)
leaked = False
try:
    sock.sendto(query("tunnel.example", 0x3300), ("198.51.100.2", 5300))
    sock.recvfrom(512)
    leaked = True
except (TimeoutError, OSError):
    pass
assert not leaked, "DNS bypass not blocked!"
print("DNS bypass blocked verified")
PY

echo "PASS: split tunneling ${1-}"
