#!/bin/sh
# DNS-through-CTRL chain proof: stub on C -> CTRL inside E -> resolver on X ->
# fake upstream on testpeer, plus the truncation path retrying over DNS/TCP
# through the tunnel.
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

# fake upstream resolver lives on testpeer: small answer for example.com,
# oversized answer for big.example to force the truncation path.
ip netns exec testpeer python3 -u - <<'PY' &
import socket
import struct

def question_end(wire):
    at = 12
    while wire[at] != 0:
        at += 1 + wire[at]
    return at + 5

def answer(query, count):
    end = question_end(query)
    out = bytearray(query[:end])
    out[2] = 0x81
    out[3] = 0x80
    out[6] = 0
    out[7] = count
    for i in range(count):
        out += b"\xc0\x0c"                     # name: pointer to the question
        out += struct.pack("!HHIH", 1, 1, 300, 4)
        out += bytes([203, 0, 113, (i % 250) + 1])
    return bytes(out)

def tcp_upstream():
    listener = socket.socket()
    listener.bind(("198.51.100.2", 5300))
    listener.listen()
    while True:
        conn, _ = listener.accept()
        with conn, conn.makefile("rb") as reader:
            size = int.from_bytes(reader.read(2), "big")
            response = answer(reader.read(size), 90)
            conn.sendall(len(response).to_bytes(2, "big") + response)

import threading
threading.Thread(target=tcp_upstream, daemon=True).start()
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("198.51.100.2", 5300))
print("upstream ready", flush=True)
while True:
    data, addr = sock.recvfrom(4096)
    big = b"big" in data[12:40]
    small = b"small" in data[12:40]
    if big:
        # Only TCP can return all 90 records.
        response = bytearray(answer(data, 0))
        response[2] |= 2
        sock.sendto(response, addr)
    elif small:
        sock.sendto(answer(data, 1), addr)
PY

ip netns exec x "$bin" x /run/keys/x.key 10.2.0.2:41002 proto0 10.77.0.2 --dns 198.51.100.2:5300 "$@" &
ip netns exec r "$bin" r /run/keys/r.key 10.1.0.1:41001 10.2.0.2:41002 "$@" &
ip netns exec c "$bin" c /run/keys/c.key 10.1.0.1:41001 proto0 10.77.0.2 --dns 127.0.0.1:5353 "$@" &

sleep 1
ip netns exec c python3 - <<'PY'
import socket
import struct

def query(name, qid):
    out = bytearray(struct.pack("!HHHHHH", qid, 0x0100, 1, 0, 0, 0))
    for label in name.split("."):
        out.append(len(label))
        out += label.encode()
    out += b"\x00" + struct.pack("!HH", 1, 1)
    return bytes(out)

def ask(name, qid, timeout=0.3):
    wire = query(name, qid)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(wire, ("127.0.0.1", 5353))
        data, _ = sock.recvfrom(8192)
        return data
    except TimeoutError:
        return None
    finally:
        sock.close()

# the tunnel handshake needs a moment; retry until the chain answers
got = None
for attempt in range(60):
    got = ask("small.example", 0x1000 + attempt)
    if got:
        break
assert got, "no DNS answer through the cascade"
assert got[3] & 0x0F == 0, ("rcode", got[3])
assert got[6] * 256 + got[7] == 1, ("ancount", got[6:8])
assert b"\xcb\x00\x71\x01" in got, "203.0.113.1 missing"
print("DNS small answer through CTRL verified")

# oversized upstream answer: stub must end up delivering the full response,
# having retried over DNS/TCP inside the tunnel after the truncation bit
big = None
for attempt in range(40):
    big = ask("big.example", 0x2000 + attempt, timeout=1.5)
    if big and big[6] * 256 + big[7] == 90:
        break
assert big and big[6] * 256 + big[7] == 90, ("big answer", big and big[6:8])
print("DNS truncated->TCP fallback verified (90 answers)")
PY

echo "PASS: dns through ctrl ${1-}"
