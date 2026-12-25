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
    case "${LEG:-second}" in
        first) legs="c:c0 r:r0" ;;
        second) legs="r:r1 x:x0" ;;
        *) echo "LEG must be first or second" >&2; exit 1 ;;
    esac
    for leg in $legs; do
        if [ "${SEGMENT-}" = 1 ]; then
            # Keep veth from handing whole trains of TCP segments to netem.
            ip -n "${leg%%:*}" link set dev "${leg##*:}" gso_max_size 1500
        fi
        ip netns exec "${leg%%:*}" tc qdisc add dev "${leg##*:}" root netem $NETEM
    done
fi

for ns in c x; do
    ip -n "$ns" tuntap add dev proto0 mode tun
    ip -n "$ns" link set dev proto0 mtu "${TUN_MTU:-1358}" up
done
ip -n c addr add 10.77.0.2/30 dev proto0
ip -n x addr add 10.77.0.1/30 dev proto0
ip -n c route add 198.51.100.2/32 dev proto0 src 10.77.0.2
ip netns exec x sysctl -qw net.ipv4.ip_forward=1
ip netns exec x nft -f "$(dirname "$0")/../linux/exit.nft"

mode=${MODE-}
case "${DIRECTION:-up}" in
    up) sender=c ;;
    down) sender=x ;;
    *) echo "DIRECTION must be up or down" >&2; exit 1 ;;
esac
if [ -n "${FQ_KBIT-}" ]; then
    case " $mode " in
        *" --tcp "*) ;;
        *) echo "FQ_KBIT is for TCP mode only" >&2; exit 1 ;;
    esac
    fq=$(dirname "$0")/../linux/rdpi-fq.sh
    ip netns exec "$sender" sh "$fq" start proto0 "$FQ_KBIT"
fi
ip netns exec x "$bin" x /run/keys/x.key 10.2.0.2:41002 proto0 10.77.0.2 $mode &
exit_pid=$!
ip netns exec r "$bin" r /run/keys/r.key 10.1.0.1:41001 10.2.0.2:41002 $mode &
relay_pid=$!
if [ "${OFFLINE_START-}" = 1 ]; then
    ip -n c route add unreachable 10.1.0.1/32
fi
ip netns exec c "$bin" c /run/keys/c.key 10.1.0.1:41001 proto0 10.77.0.2 $mode &
client=$!
unset NODES
if [ "${PIN-}" = 1 ]; then
    export NODES="$client $relay_pid $exit_pid"
    python3 - <<'PY'
import os
cpus = sorted(os.sched_getaffinity(0))
if len(cpus) < 3:
    raise SystemExit("PIN=1 needs at least three allowed CPUs")
if len(cpus) >= 5:
    cpus = cpus[::2]
for pid, cpu in zip(os.environ["NODES"].split(), cpus):
    os.sched_setaffinity(int(pid), {cpu})
print("C/R/X CPUs", *cpus[:3])
PY
fi
sleep 1
if [ "${OFFLINE_START-}" = 1 ]; then
    ip -n c route del unreachable 10.1.0.1/32
    kill -0 "$client"
fi
if [ -n "${OUTAGE-}" ]; then
    ip netns exec c ping -q -c 1 -W 5 198.51.100.2
    # Drop both directions without link-down, RST or ICMP feedback.
    ip netns exec r nft -f - <<'EOF'
table inet outage {
    chain input { type filter hook input priority 0; iifname "r0" drop; }
    chain output { type filter hook output priority 0; oifname "r0" drop; }
}
EOF
    ip netns exec c ping -c 1 -W 1 198.51.100.2 >/dev/null &
    sleep "$OUTAGE"
    ip netns exec r nft delete table inet outage
    ip netns exec c python3 - <<'PY'
import subprocess
import time
start = time.monotonic()
while time.monotonic() - start < 90:
    if subprocess.call(["ping", "-q", "-c", "1", "-W", "1", "198.51.100.2"],
                       stdout=subprocess.DEVNULL) == 0:
        print(f"Recovered after {time.monotonic() - start:.2f}s")
        break
else:
    raise SystemExit("Tunnel did not recover")
PY
fi

# One transfer per isolated run. The receiving end checks the payload and
# acknowledges the last byte, so buffering the upload locally cannot win.
cat >/run/transfer.py <<'PY'
import os
import socket
import sys
import time

def tun_packets():
    with open("/proc/net/dev") as f:
        fields = next(line for line in f if line.strip().startswith("proto0:")).split()
    return int(fields[2]), int(fields[10])

def counters():
    result = []
    for pid in os.environ.get("NODES", "").split():
        with open(f"/proc/{pid}/stat") as f:
            ticks = sum(map(int, f.read().split()[13:15]))
        with open(f"/proc/{pid}/net/snmp") as f:
            names, values = (line.split() for line in f if line.startswith("Tcp:"))
        result.append((ticks, int(values[names.index("RetransSegs")])))
    return result

server = sys.argv[1] == "server"
download = os.environ.get("DIRECTION", "up") == "down"
peer = ("198.51.100.2", 9001)
chunk = bytes(range(256)) * 256
total = int(os.environ.get("SIZE", "20")) * 1024 * 1024
assert total > 0
if server:
    listener = socket.socket()
    listener.bind(peer)
    listener.listen(1)
    listener.settimeout(15)
    conn, _ = listener.accept()
else:
    before = counters()
    packets = tun_packets()
    start = time.monotonic()
    conn = socket.create_connection(peer, timeout=10)
    connected = time.monotonic()
with conn:
    conn.settimeout(120)
    if download == server:
        for _ in range(total // len(chunk)):
            conn.sendall(chunk)
        conn.shutdown(socket.SHUT_WR)
        assert conn.recv(1) == b"1"
    else:
        with conn.makefile("rb") as stream:
            for _ in range(total // len(chunk)):
                assert stream.read(len(chunk)) == chunk
            assert stream.read(1) == b""
        conn.sendall(b"1")
if not server:
    elapsed = time.monotonic() - start
    rx, tx = (n - old for n, old in zip(tun_packets(), packets))
    print(f"TCP connect {(connected - start) * 1000:.1f} ms, client TUN RX/TX "
          f"{rx / elapsed:.0f}/{tx / elapsed:.0f} packets/s")
    print(f"TCP throughput: {total / elapsed / 1048576:.1f} MiB/s in {elapsed:.2f}s "
          f"({total * 8 / elapsed / 1e6:.2f} Mbit/s)")
    for node, (ticks, retrans), (t0, r0) in zip("CRX", counters(), before):
        cpu = (ticks - t0) * 100 / os.sysconf("SC_CLK_TCK") / elapsed
        print(f"{node} CPU {cpu:.1f}% namespace RetransSegs {retrans - r0}")
PY
ip netns exec testpeer python3 /run/transfer.py server &
target=$!
sleep 2
if [ "${PING-}" = 1 ]; then
    ip netns exec c env LC_ALL=C ping -i 0.1 -W 2 198.51.100.2 >/run/ping &
    probe=$!
fi
ip netns exec c python3 /run/transfer.py client
if [ "${PING-}" = 1 ]; then
    kill -INT "$probe"
    wait "$probe" || true
    python3 - <<'PY'
import math
import re
data = open("/run/ping").read()
rtt = sorted(map(float, re.findall(r"time[=<]([0-9.]+)", data)))
if not rtt:
    raise SystemExit("No RTT samples during transfer")
print("RTT replies", len(rtt), "p50/p95/p99 ms",
      *(rtt[math.ceil(q * len(rtt)) - 1] for q in (.5, .95, .99)))
PY
fi
wait "$target"
if [ -n "${FQ_KBIT-}" ]; then
    ip netns exec "$sender" tc -s qdisc show dev proto0
    ip netns exec "$sender" sh "$fq" stop proto0
fi
echo "SPEED-PASS"
