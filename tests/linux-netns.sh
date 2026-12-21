#!/bin/sh
set -eu

if [ "${1-}" != "--isolated" ]; then
    script=$(realpath "$0")
    binary=$(realpath "${1:-$(dirname "$script")/../dist/proto-linux-amd64}")
    shift 2>/dev/null || true
    exec unshare --user --map-root-user --net --mount --pid --fork --mount-proc \
        sh "$script" --isolated "$binary" "$@"
fi

# Never run network setup in the caller's namespaces. PID 1 owns all test processes.
[ "$$" = 1 ] && [ "$(ip -o link show | wc -l)" = 1 ] || exit 1
bin=$2
root=$(dirname "$(dirname "$(realpath "$0")")")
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

# LINK_MTU=1400 shrinks the R-X link, forcing LIMIT feedback and inner clamping.
if [ -n "${LINK_MTU:-}" ]; then
    ip -n r link set dev r1 mtu "$LINK_MTU"
    ip -n x link set dev x0 mtu "$LINK_MTU"
fi

# DROP_FRAG=1 emulates middleboxes that kill fragmented outer datagrams.
if [ -n "${DROP_FRAG:-}" ]; then
    for ns in r x; do
        ip netns exec "$ns" nft add table ip fragdrop
        ip netns exec "$ns" nft add chain ip fragdrop input '{ type filter hook input priority 0; }'
        ip netns exec "$ns" nft add rule ip fragdrop input ip frag-off \& 0x3fff != 0 drop
    done
fi

# The two UDP modes have different encapsulation budgets.
min_v6_link=1362
for flag in "$@"; do
    if [ "$flag" = --reliable ]; then min_v6_link=1370; fi
done
export min_v6_link
for ns in c x; do
    ip -n "$ns" tuntap add dev proto0 mode tun
    ip -n "$ns" link set dev proto0 mtu "${TUN_MTU:-1358}" up
done
ip -n c addr add 10.77.0.2/30 dev proto0
ip -n x addr add 10.77.0.1/30 dev proto0
ip -n c route add 198.51.100.2/32 dev proto0 src 10.77.0.2
ip netns exec x sysctl -qw net.ipv4.ip_forward=1
ip netns exec x sysctl -qw net.ipv6.conf.all.forwarding=1

# IPv6 inside the tunnel: ULA derived on both ends, public-test subnet on the exit link.
ip -n c addr add fd77:9::a4d:2/64 dev proto0 nodad
ip -n x addr add fd77:9::a4d:1/64 dev proto0 nodad
ip -n x addr add 2001:db8:1::1/64 dev eth0 nodad
ip -n testpeer addr add 2001:db8:1::2/64 dev peer0 nodad
ip -n c route add 2001:db8:1::/64 dev proto0
ip -n testpeer route add fd77:9::/64 via 2001:db8:1::1 2>/dev/null || true
ip netns exec x nft -f "$root/linux/exit.nft"

ip netns exec x "$bin" x /run/keys/x.key 10.2.0.2:41002 proto0 10.77.0.2 "$@" &
ip netns exec r "$bin" r /run/keys/r.key 10.1.0.1:41001 10.2.0.2:41002 "$@" &
ip netns exec c "$bin" c /run/keys/c.key 10.1.0.1:41001 proto0 10.77.0.2 "$@" &

# The target has no default route and cannot reach C except through SNAT on X.
ip netns exec testpeer python3 -u - <<'PY' &
import hashlib
import os
import socket

listener = socket.socket()
listener.bind(("198.51.100.2", 9001))
listener.listen(1)
listener.settimeout(12)

v6echo = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
v6echo.bind(("2001:db8:1::2", 9000))

listener6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
listener6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener6.bind(("2001:db8:1::2", 9002))
listener6.listen(1)
listener6.settimeout(12)

with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
    sock.bind(("198.51.100.2", 9000))
    sock.settimeout(12)
    data, addr = sock.recvfrom(2048)
    want = int(os.environ.get("UDP_SIZE", "1330"))
    assert addr[0] == "198.51.100.1" and len(data) == want, (addr, len(data))
    print("observed exit:", addr[0])
    sock.sendto(data[::-1], addr)

if int(os.environ.get("LINK_MTU", "1500")) < int(os.environ["min_v6_link"]):
    v6echo.settimeout(1)
    try:
        v6echo.recvfrom(2048)
        raise AssertionError("IPv6 reached peer below minimum MTU")
    except TimeoutError:
        print("IPv6 blocked below minimum MTU")
else:
    v6echo.settimeout(12)
    data, addr = v6echo.recvfrom(2048)
    assert addr[0] == "2001:db8:1::1", addr  # masqueraded to the exit link address
    print("observed exit v6:", addr[0])
    v6echo.sendto(data[::-1], addr)
    v6echo.close()

    conn6, peer6 = listener6.accept()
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
    conn.sendall(bytes(65536))
    digest = hashlib.sha256()
    while block := conn.recv(16384):
        digest.update(block)
    conn.sendall(digest.digest())
PY
target=$!
ip netns exec c python3 - <<'PY'
import hashlib
import os
import socket

udp_size = int(os.environ.get("UDP_SIZE", "1330"))
data = os.urandom(udp_size)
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
# IPv6 through the tunnel first: UDP echo then a TCP digest exchange.
if int(os.environ.get("LINK_MTU", "1500")) < int(os.environ["min_v6_link"]):
    # Even without padding a 1280-byte IPv6 packet cannot fit.
    with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as sock6:
        sock6.settimeout(0.5)
        sock6.sendto(b"blocked", ("2001:db8:1::2", 9000))
        try:
            sock6.recvfrom(2048)
            raise AssertionError("IPv6 enabled below minimum MTU")
        except TimeoutError:
            pass
else:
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
with socket.create_connection(("198.51.100.2", 9001), timeout=10) as conn:
    reader = conn.makefile("rb")
    assert reader.read(65536) == bytes(65536)
    conn.sendall(data)
    conn.shutdown(socket.SHUT_WR)
    assert reader.read(32) == hashlib.sha256(data).digest()
print(f"UDP {udp_size} bytes + TCP 256 KiB up / 64 KiB down verified")
PY
wait "$target"
ip netns exec c ping -4 -q -c 3 -W 2 198.51.100.2
echo "PASS: C -> R -> X -> testpeer -> X -> R -> C ${1-}"
