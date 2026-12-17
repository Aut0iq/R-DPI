#!/bin/sh
# Probe-relay test: a garbage connection to the cascade listener must end up
# spliced to the cover server, while the real handshake still works.
set -eu

if [ "${1-}" != "--isolated" ]; then
    script=$(realpath "$0")
    binary=$(realpath "${1:-/tmp/proto-mask}")
    exec unshare --user --map-root-user --net --mount --pid --fork --mount-proc \
        sh "$script" --isolated "$binary"
fi

[ "$$" = 1 ] || exit 1
bin=$2
root=$(dirname "$(dirname "$(realpath "$0")")")
mount -t tmpfs -o mode=0755 tmpfs /run
mkdir /run/netns
"$bin" init /run/keys
for ns in r testpeer; do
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
pair r r0 10.1.0.1 testpeer peer0 10.1.0.2

# cover echo server on the peer
ip netns exec testpeer python3 -u - <<'PY' &
import socket
srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("10.1.0.2", 8443))
srv.listen(4)
print("cover-listening", flush=True)
while True:
    conn, _ = srv.accept()
    data = conn.recv(4096)
    conn.sendall(b"COVER-REPLIED:" + data)
    conn.close()
PY

# relay with cover enabled; X address is unused for this test but must parse
ip netns exec r "$bin" r /run/keys/r.key 10.1.0.1:41001 10.1.0.2:41002 --tcp --tls www.microsoft.com --cover 10.1.0.2:8443 &
sleep 2

# garbage probe from the peer itself
result=$(ip netns exec testpeer python3 -u - <<'PY'
import socket
s = socket.create_connection(("10.1.0.1", 41001), timeout=5)
s.sendall(b"garbage-probe-bytes")
s.settimeout(5)
try:
    print(s.recv(4096).decode(), flush=True)
except socket.timeout:
    print("TIMEOUT-NO-REPLY", flush=True)
PY
)
echo "probe got: $result"
case "$result" in
    COVER-REPLIED:garbage-probe-bytes*) echo "PASS: probe relayed to cover";;
    *) echo "FAIL: cover relay did not answer"; exit 1;;
esac
