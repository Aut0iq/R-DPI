#!/bin/sh
# Test-only throughput measurement of the cascade inside isolated netns (no internet).
set -eu

if [ "${1-}" != "--isolated" ]; then
    script=$(realpath "$0")
    binary=$(realpath "${1:-$(dirname "$script")/../dist/proto-linux-amd64}")
    exec unshare --user --map-root-user --net --mount --pid --fork --mount-proc \
        sh "$script" --isolated "$binary"
fi

[ "$$" = 1 ] && [ "$(ip -o link show | wc -l)" = 1 ] || exit 1
bin=$2
mount -t tmpfs -o mode=0755 tmpfs /run
mkdir /run/netns
for ns in c r x testpeer; do ip netns add "$ns"; done
"$bin" init /run/keys

pair() {
    ip link add "$2" netns "$1" type veth peer name "$5" netns "$4"
    ip -n "$1" addr add "$3/30" dev "$2"
    ip -n "$4" addr add "$6/30" dev "$5"
    ip -n "$1" link set "$2" up
    ip -n "$4" link set "$5" up
}
pair c c0 10.1.0.2 r r0 10.1.0.1
pair r r1 10.2.0.1 x x0 10.2.0.2
pair x eth0 198.51.100.1 testpeer peer0 198.51.100.2

# Optional NETEM args: e.g. "delay 85ms" on the R<->X legs to mimic the internet.
# NETEM=hoster emulates the production RU hoster: UDP policed to ~800kbit
# (74pps x 1358B), TCP flows with delay only.
if [ "${NETEM-}" = hoster ]; then
    for leg in r:r1 x:x0; do
        ns=${leg%%:*}; dev=${leg##*:}
        ip netns exec "$ns" sh -ec "
            tc qdisc add dev $dev root handle 1: prio bands 3 priomap 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2
            tc qdisc add dev $dev parent 1:1 handle 11: netem delay 85ms 5ms rate 800kbit
            tc qdisc add dev $dev parent 1:2 handle 12: netem delay 85ms 5ms
            tc qdisc add dev $dev parent 1:3 handle 13: netem delay 85ms 5ms
            tc filter add dev $dev parent 1:0 protocol ip u32 match ip protocol 17 0xff flowid 1:1
            tc filter add dev $dev parent 1:0 protocol ip u32 match ip protocol 6 0xff flowid 1:2
        "
    done
elif [ "${NETEM-}" ]; then
    ip netns exec r tc qdisc add dev r1 root netem $NETEM
    ip netns exec x tc qdisc add dev x0 root netem $NETEM
fi

for ns in c x; do
    ip -n "$ns" tuntap add dev proto0 mode tun
    ip -n "$ns" link set dev proto0 mtu 1358 up
done
ip -n c addr add 10.77.0.2/30 dev proto0
ip -n x addr add 10.77.0.1/30 dev proto0
ip -n c route add 198.51.100.2/32 dev proto0 src 10.77.0.2
ip netns exec x sysctl -qw net.ipv4.ip_forward=1
ip netns exec x nft -f "$(dirname "$0")/../linux/exit.nft"

mode=${MODE-}
ip netns exec x "$bin" x /run/keys/x.key 10.2.0.2:41002 proto0 10.77.0.2 $mode &
ip netns exec r "$bin" r /run/keys/r.key 10.1.0.1:41001 10.2.0.2:41002 $mode &
ip netns exec c "$bin" c /run/keys/c.key 10.1.0.1:41001 proto0 10.77.0.2 $mode &
sleep 1

ip netns exec testpeer python3 -u - <<'PY' &
import socket
listener = socket.socket()
listener.bind(("198.51.100.2", 9001))
listener.listen(1)
listener.settimeout(15)
conn, peer = listener.accept()
with conn:
    conn.settimeout(20)
    total = 0
    while block := conn.recv(65536):
        total += len(block)
    conn.sendall(total.to_bytes(8, "big"))
    print("server received", total, flush=True)
PY
target=$!
sleep 2
ip netns exec c python3 - <<'PY'
import socket
import time
import os
chunk = bytes(65536)
total = int(os.environ.get("SIZE", "20")) * 1024 * 1024
start = time.monotonic()
with socket.create_connection(("198.51.100.2", 9001), timeout=10) as conn:
    sent = 0
    while sent < total:
        conn.sendall(chunk)
        sent += len(chunk)
    conn.shutdown(socket.SHUT_WR)
    # The kernel can still hold several MiB at 800 kbit/s.
    conn.settimeout(120)
    assert int.from_bytes(conn.makefile("rb").read(8), "big") == total
elapsed = time.monotonic() - start
print(f"TCP throughput: {total / elapsed / 1048576:.1f} MiB/s in {elapsed:.1f}s")
PY
wait "$target"
echo "SPEED-PASS"
