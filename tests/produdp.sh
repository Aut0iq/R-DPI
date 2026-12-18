#!/bin/bash
# Production-path test in UDP mode: session, ping, egress, and DNS over CTRL.
set -u
BIN=/mnt/f/Proto/target/x86_64-unknown-linux-musl/release/proto
pkill -f "proto c /root/c-prod" 2>/dev/null
sleep 0.5
ip link del proto9 2>/dev/null
ip tuntap add dev proto9 mode tun user root
ip link set proto9 mtu 1280 up
# UDP client pair on the production layout is 10.77.0.2 (rdpi0)
ip addr add 10.77.0.2/32 dev proto9
echo "--- starting udp client"
nohup $BIN c /root/c-prod.key 185.28.173.203:41001 proto9 10.77.0.2 > /tmp/prod-u.log 2>&1 &
sleep 4
echo "--- client log:"
head -4 /tmp/prod-u.log
echo "--- ping through tunnel:"
ping -c 2 -W 3 -I proto9 77.88.8.8 2>&1 | tail -2
echo "--- egress IP through tunnel:"
timeout 12 curl -s --interface proto9 "https://ifconfig.me" 2>&1 | head -c 60
echo
echo UDP-DONE
