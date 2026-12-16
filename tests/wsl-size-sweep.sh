#!/bin/sh
# Test-only: controlled size sweep through the live cascade, single client.
cp /mnt/f/Proto/.build/c-wsl.key /tmp/c.key 2>/dev/null
chmod 600 /tmp/c.key
pkill -f 'proto-linux-amd64 c' 2>/dev/null
sleep 0.3
ip link del proto0 2>/dev/null
ip tuntap add dev proto0 mode tun user root
ip link set dev proto0 mtu 1280 up
ip addr add 10.77.0.2/30 dev proto0 2>/dev/null
nohup /mnt/f/Proto/dist/proto-linux-amd64 c /tmp/c.key 185.28.173.203:41001 proto0 10.77.0.2 > /tmp/protoc.log 2>&1 &
sleep 3
head -1 /tmp/protoc.log
for size in 64 200 500 1000 1200; do
    echo "== size $size:"
    ping -c 4 -i 0.4 -W 2 -I proto0 -s "$size" 1.1.1.1 2>&1 | tail -1
done
echo sweep-done
