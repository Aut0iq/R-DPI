#!/bin/sh
for pid in $(pgrep -x proto-glibc); do kill $pid 2>/dev/null; done
sleep 0.5
ip link del proto1 2>/dev/null
ip tuntap add dev proto1 mode tun user root
ip link set dev proto1 mtu 1280 up
ip addr add 10.77.1.2/30 dev proto1 2>/dev/null
nohup /root/proto-glibc c /root/c.key 185.28.173.203:41001 proto1 10.77.1.2 --tcp > /root/protoc.log 2>&1 &
sleep 4
head -1 /root/protoc.log
echo '-- small download 1MB:'
curl -s --interface proto1 -o /dev/null -w 'speed: %{speed_download} B/s code %{http_code} err %{errormsg}\n' -m 20 'https://speed.cloudflare.com/__down?bytes=1000000' 2>&1
echo '-- medium 20MB:'
curl -s --interface proto1 -o /dev/null -w 'speed: %{speed_download} B/s code %{http_code} err %{errormsg}\n' -m 40 'https://speed.cloudflare.com/__down?bytes=20000000' 2>&1
for pid in $(pgrep -x proto-glibc); do kill $pid 2>/dev/null; done
ip link del proto1 2>/dev/null
echo curldiag-done
