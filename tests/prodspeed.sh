#!/bin/bash
set -u
BIN=/mnt/f/Proto/target/x86_64-unknown-linux-musl/release/proto
TARGET=http://cachefly.cachefly.net/10mb.test
cp /mnt/f/Proto/.build/c-prod.key /root/c-prod.key
chmod 600 /root/c-prod.key
echo "--- DIRECT no tunnel:"
B=$(curl -s -o /dev/null -w '%{speed_download}' --max-time 60 "$TARGET")
python3 -c "print(f'direct: {$B*8/1e6:.2f} Mbps')" 2>/dev/null || echo "direct curl bytes/s: $B"
ip link del proto9 2>/dev/null
pkill -f "proto c /root/c-prod" 2>/dev/null
sleep 0.5
ip tuntap add dev proto9 mode tun user root
ip link set proto9 mtu 1280 up
ip addr add 10.77.1.2/32 dev proto9
nohup $BIN c /root/c-prod.key 185.28.173.203:41001 proto9 10.77.1.2 --tcp --tls invocation.ru > /tmp/prod-c.log 2>&1 &
sleep 5
echo "--- client log:"
head -3 /tmp/prod-c.log
echo "--- TUNNEL tcp-tls:"
B=$(curl -s -o /dev/null -w '%{speed_download}' --interface proto9 --max-time 90 "$TARGET")
python3 -c "print(f'tunnel-tls: {$B*8/1e6:.2f} Mbps')" 2>/dev/null || echo "tunnel curl bytes/s: $B"
echo SPEED-DONE
