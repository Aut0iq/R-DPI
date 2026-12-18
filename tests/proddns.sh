#!/bin/bash
# Production DNS-over-CTRL test: client stub -> CTRL -> exit resolver -> 1.1.1.1.
set -u
BIN=/mnt/f/Proto/target/x86_64-unknown-linux-musl/release/proto
pkill -f "proto c /root/c-prod" 2>/dev/null
sleep 0.5
ip link del proto9 2>/dev/null
ip tuntap add dev proto9 mode tun user root
ip link set proto9 mtu 1280 up
ip addr add 10.77.0.2/32 dev proto9
nohup $BIN c /root/c-prod.key 185.28.173.203:41001 proto9 10.77.0.2 --dns 127.0.0.53:53 > /tmp/prod-d.log 2>&1 &
sleep 4
echo "--- client log:"
head -4 /tmp/prod-d.log
echo "--- dig through CTRL:"
dig @127.0.0.53 +time=5 +tries=1 example.com A 2>&1 | grep -E "status:|^example.com" | head -3
echo "--- second name:"
dig @127.0.0.53 +time=5 +tries=1 ya.ru A 2>&1 | grep -E "status:|^ya.ru" | head -3
echo DNS-DONE
