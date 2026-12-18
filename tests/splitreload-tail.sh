#!/bin/bash
# policy reload proof: flip tunnel.example to direct mid-run and verify the
# path of a live alias changes without any daemon restart.
set -x
mount -t tmpfs -o mode=0755 tmpfs /run 2>/dev/null
mkdir -p /run/netns
bin=/mnt/f/Proto/target/release/proto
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
ip netns exec x nft -f /mnt/f/Proto/linux/exit.nft
ip -n c route add default via 10.1.0.1
ip netns exec r sysctl -qw net.ipv4.ip_forward=1
# r forwards direct traffic onward to testpeer for this test: the target
# lives behind BOTH paths, only the source address differs
ip netns exec r nft add table ip rnat
ip netns exec r nft add chain ip rnat postrouting '{ type nat hook postrouting priority srcnat; }'
ip netns exec r nft add rule ip rnat postrouting oifname r1 ip saddr 10.1.0.2 masquerade
# testpeer routes back to r's transfer net
ip -n testpeer route add 10.2.0.0/30 via 198.51.100.1 2>/dev/null
ip -n x route add 10.2.0.0/30 dev x0 2>/dev/null

cat > /run/policy.txt <<'EOF'
default deny
tunnel tunnel.example
EOF

ip netns exec testpeer python3 -u /mnt/f/Proto/tests/splitupstream.py &
ip netns exec r python3 -u /mnt/f/Proto/tests/splitdirectsvc.py &
ip netns exec testpeer python3 -u /mnt/f/Proto/tests/splittunnelsvc.py &
sleep 1
ip netns exec x "$bin" x /run/keys/x.key 10.2.0.2:41002 proto0 10.77.0.2 --dns 198.51.100.2:5300 &
ip netns exec r "$bin" r /run/keys/r.key 10.1.0.1:41001 10.2.0.2:41002 &
ip netns exec c "$bin" c /run/keys/c.key 10.1.0.1:41001 proto0 10.77.0.2 --dns 127.0.0.1:5353 --policy /run/policy.txt &
sleep 3

ip netns exec c python3 /mnt/f/Proto/tests/splitreload-verify.py
echo "RELOAD TEST DONE"
