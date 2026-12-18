#!/bin/sh
# controlled load through PRODUCTION cascade + CPU sampling on both servers
set -u
cp /mnt/f/Proto/.build/c-wsl.key /root/c.key 2>/dev/null
chmod 600 /root/c.key
cp /mnt/f/Proto/target/release/proto /root/proto-glibc 2>/dev/null || cp /mnt/f/Proto/dist/proto-linux-amd64 /root/proto-glibc

for pid in $(pgrep -x proto-glibc); do kill $pid 2>/dev/null; done
sleep 0.5
ip link del proto1 2>/dev/null
ip tuntap add dev proto1 mode tun user root
ip link set dev proto1 mtu 1280 up
ip addr add 10.77.1.2/30 dev proto1 2>/dev/null
nohup /root/proto-glibc c /root/c.key 185.28.173.203:41001 proto1 10.77.1.2 --tcp > /root/protoc.log 2>&1 &
sleep 4
echo '-- client:'
head -1 /root/protoc.log
ping -c 2 -W 2 -I proto1 1.1.1.1 >/dev/null 2>&1 && echo 'ping OK' || { echo 'ping FAIL — aborting load test'; exit 1; }

# start downloads in parallel (3 streams to saturate), sample CPU during
(curl -s --interface proto1 -o /dev/null -w 'dl1: %{speed_download} B/s\n' -m 25 'https://speed.cloudflare.com/__down?bytes=60000000' > /root/dl1.txt 2>&1) &
(curl -s --interface proto1 -o /dev/null -w 'dl2: %{speed_download} B/s\n' -m 25 'https://speed.cloudflare.com/__down?bytes=60000000' > /root/dl2.txt 2>&1) &
sleep 2

echo '-- cpu during load (RU then FI, 6 x 1s):'
echo -n 'RU proto%cpu: '
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203 'for i in 1 2 3 4 5 6; do top -bn1 | grep "proto" | head -1 | awk "{print \$9}"; sleep 1; done' </dev/null 2>/dev/null | tr '\n' ' '
echo
echo -n 'FI proto%cpu: '
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi root@2.26.142.242 'for i in 1 2 3 4 5 6; do top -bn1 | grep "proto" | head -1 | awk "{print \$9}"; sleep 1; done' </dev/null 2>/dev/null | tr '\n' ' '
echo

sleep 12
echo '-- download results:'
cat /root/dl1.txt /root/dl2.txt 2>/dev/null

for pid in $(pgrep -x proto-glibc); do kill $pid 2>/dev/null; done
ip link del proto1 2>/dev/null
echo prodload-done
