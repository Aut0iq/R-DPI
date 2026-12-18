#!/bin/sh
# single clean client start — no self-matching pkill
for pid in $(pgrep -x proto-mask); do kill $pid 2>/dev/null; done
sleep 1
ip link del proto9 2>/dev/null
ip tuntap add dev proto9 mode tun user root
ip link set dev proto9 mtu 1280 up
ip addr add 10.77.9.2/30 dev proto9 2>/dev/null
nohup /root/proto-mask c /root/mt-c.key 185.28.173.203:41901 proto9 10.77.9.2 --tcp > /root/protoc9.log 2>&1 &
sleep 5
echo '-- log:'
head -3 /root/protoc9.log
echo '-- ping X tun endpoint:'
ping -c 2 -W 2 -I proto9 10.77.9.1 2>&1 | tail -1
echo '-- ping external:'
ping -c 2 -W 2 -I proto9 1.1.1.1 2>&1 | tail -1
