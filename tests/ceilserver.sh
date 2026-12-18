#!/bin/sh
# decisive ceiling test: client runs ON the RU server, chain client(RU)->R(RU)->X(FI)->net
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203 '
set -u
# test client key — copy from c.key derived earlier; use mt keys already on servers
ls /tmp/mt-r.key >/dev/null 2>&1 || { echo no-mt-key; exit 1; }
# rebuild c.key from r+x impossible here — use mt-c uploaded separately
ls /tmp/mt-c.key >/dev/null 2>&1 || { echo need-c-key; exit 2; }
for pid in $(pgrep -f "proto-mask c"); do kill $pid 2>/dev/null; done
sleep 0.5
ip link del mt0 2>/dev/null
ip tuntap add dev mt0 mode tun user root
ip link set dev mt0 mtu 1280 up
ip addr add 10.77.9.2/30 dev mt0 2>/dev/null
nohup /tmp/proto-mask c /tmp/mt-c.key 127.0.0.1:41901 mt0 10.77.9.2 --tcp > /tmp/mt-c.log 2>&1 &
sleep 4
echo "-- client log:"
head -2 /tmp/mt-c.log
ping -c 2 -W 2 -I mt0 1.1.1.1 >/dev/null 2>&1 && echo "ping OK" || echo "ping FAIL"
echo "-- download 20MB:"
curl -s --interface mt0 -o /dev/null -w "speed: %{speed_download} B/s code %{http_code}\n" -m 30 "https://speed.cloudflare.com/__down?bytes=20000000" 2>&1
echo "-- cpu of x during that was sampled remotely"
for pid in $(pgrep -f "proto-mask c"); do kill $pid 2>/dev/null; done
ip link del mt0 2>/dev/null
echo done
' </dev/null 2>&1
