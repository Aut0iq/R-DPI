#!/bin/sh
# runs ON the RU server: client -> local R -> X(FI) -> net
set -u
for pid in $(pgrep -f "proto-mask c" | grep -v $$); do kill $pid 2>/dev/null; done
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
echo "-- download 20MB measuring:"
curl -s --interface mt0 -o /dev/null -w "speed: %{speed_download} B/s = %{size_download} bytes in %{time_total}s\n" -m 30 "https://speed.cloudflare.com/__down?bytes=20000000" 2>&1
for pid in $(pgrep -f "proto-mask c" | grep -v $$); do kill $pid 2>/dev/null; done
ip link del mt0 2>/dev/null
echo remote-done
