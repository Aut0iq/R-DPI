#!/bin/sh
# Test-only: single-client throughput measurement of the live cascade.
pgrep -f 'proto-linux-amd64 c' >/dev/null || {
    cp /mnt/f/Proto/.build/c-wsl.key /tmp/c.key 2>/dev/null
    chmod 600 /tmp/c.key
    ip link del proto0 2>/dev/null
    ip tuntap add dev proto0 mode tun user root
    ip link set dev proto0 mtu 1280 up
    ip addr add 10.77.0.2/30 dev proto0 2>/dev/null
    nohup /mnt/f/Proto/dist/proto-linux-amd64 c /tmp/c.key 185.28.173.203:41001 proto0 10.77.0.2 > /tmp/protoc.log 2>&1 &
    sleep 3
}
echo 'run1:'
curl -s --interface proto0 -o /dev/null -w '%{speed_download} B/s in %{time_total}s\n' -m 45 'https://speed.cloudflare.com/__down?bytes=10000000'
echo 'run2:'
curl -s --interface proto0 -o /dev/null -w '%{speed_download} B/s in %{time_total}s\n' -m 45 'https://speed.cloudflare.com/__down?bytes=10000000'
echo 'direct-baseline:'
curl -s -o /dev/null -w '%{speed_download} B/s in %{time_total}s\n' -m 45 'https://speed.cloudflare.com/__down?bytes=10000000'
