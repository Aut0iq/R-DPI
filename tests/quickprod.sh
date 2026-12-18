#!/bin/sh
# quick production connectivity check from WSL, tcp raw
for pid in $(pgrep -x proto-glibc); do kill $pid 2>/dev/null; done
for pid in $(pgrep -x proto-mask); do kill $pid 2>/dev/null; done
sleep 0.5
ip link del proto1 2>/dev/null
ip tuntap add dev proto1 mode tun user root
ip link set dev proto1 mtu 1280 up
ip addr add 10.77.1.2/30 dev proto1 2>/dev/null
nohup /root/proto-glibc c /root/c.key 185.28.173.203:41001 proto1 10.77.1.2 --tcp > /root/protoc.log 2>&1 &
sleep 5
echo '-- log:'
head -2 /root/protoc.log
ping -c 2 -W 2 -I proto1 1.1.1.1 >/dev/null 2>&1 && echo PING-OK || echo PING-FAIL
for pid in $(pgrep -x proto-glibc); do kill $pid 2>/dev/null; done
ip link del proto1 2>/dev/null
echo quick-done
