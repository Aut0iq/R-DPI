#!/bin/bash
# Full production-path test: WSL client -> relay RU -> exit FI -> internet.
# Uses the phone's own key material (phone is disconnected — no conflict).
set -u
BIN=/mnt/f/Proto/target/x86_64-unknown-linux-musl/release/proto
ip link del proto9 2>/dev/null
pkill -f "proto c /root/c-prod" 2>/dev/null
sleep 0.3
ip tuntap add dev proto9 mode tun user root
ip link set proto9 mtu 1280 up
ip addr add 10.77.1.2/32 dev proto9
echo "--- starting tcp-tls client"
nohup $BIN c /root/c-prod.key 185.28.173.203:41001 proto9 10.77.1.2 --tcp --tls invocation.ru > /tmp/prod-c.log 2>&1 &
sleep 4
echo "--- client log:"
cat /tmp/prod-c.log | head -4
echo "--- ping through tunnel:"
ping -c 2 -W 3 -I proto9 77.88.8.8 2>&1 | tail -2
echo "--- egress IP seen through tunnel:"
timeout 12 curl -s --interface proto9 "https://ifconfig.me" 2>&1 | head -c 60
echo
echo "--- direct egress for comparison:"
timeout 8 curl -s "https://ifconfig.me" 2>&1 | head -c 60
echo
echo E2E-DONE
