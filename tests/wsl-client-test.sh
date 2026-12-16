#!/bin/sh
# Test-only: throughput of the live cascade from WSL, tunnel vs direct.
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
echo '-- client log:'
head -2 /tmp/protoc.log
echo '-- ping through tunnel:'
ping -c 4 -W 2 -I proto0 1.1.1.1 2>&1 | tail -2
echo '-- tunnel download 10MB:'
curl -s --interface proto0 -o /dev/null -w '%{speed_download} B/s in %{time_total}s\n' -m 60 'https://speed.cloudflare.com/__down?bytes=10000000' 2>&1
echo '-- tunnel download repeat:'
curl -s --interface proto0 -o /dev/null -w '%{speed_download} B/s in %{time_total}s\n' -m 60 'https://speed.cloudflare.com/__down?bytes=10000000' 2>&1
