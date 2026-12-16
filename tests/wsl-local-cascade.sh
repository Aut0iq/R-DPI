#!/bin/sh
# Test-only: end-to-end smoke of the locally installed both-mode cascade.
ip link del proto0 2>/dev/null
ip tuntap add dev proto0 mode tun user root
ip link set dev proto0 mtu 1280 up
ip addr add 10.77.1.2/30 dev proto0 2>/dev/null
cp /tmp/rdpi-test/stage/c.key /tmp/c-local.key 2>/dev/null
chmod 600 /tmp/c-local.key
pkill -f 'c /tmp/c-local' 2>/dev/null
sleep 0.3
nohup /mnt/f/Proto/dist/proto-linux-amd64 c /tmp/c-local.key 127.0.0.1:41001 proto0 10.77.1.2 --tcp > /tmp/protoc-local.log 2>&1 &
sleep 3
echo '-- client log:'
head -3 /tmp/protoc-local.log
ping -c 2 -W 2 -I proto0 1.1.1.1 2>&1 | tail -2
pkill -f 'c /tmp/c-local' 2>/dev/null
echo LOCAL-CASCADE-DONE
