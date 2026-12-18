#!/bin/sh
# driver: ensure test cascade up, push remote script, run it, sample FI cpu in parallel
set -u
sed -i 's/\r$//' /mnt/f/Proto/tests/ceilremote.sh

ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 '
    ip tuntap add dev rdpi9 mode tun 2>/dev/null
    ip link set dev rdpi9 mtu 1358 up 2>/dev/null
    ip addr add 10.77.9.1/30 dev rdpi9 2>/dev/null
    pgrep -f "proto-mask x" >/dev/null || nohup /tmp/proto-mask x /tmp/mt-x.key 0.0.0.0:41902 rdpi9 10.77.9.2 --tcp >/tmp/mt-x.log 2>&1 &
    sleep 1
    pgrep -f "proto-mask x" >/dev/null && echo x-alive || echo x-dead' </dev/null
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
    pgrep -f "proto-mask r" >/dev/null || nohup /tmp/proto-mask r /tmp/mt-r.key 0.0.0.0:41901 2.26.142.242:41902 --tcp >/tmp/mt-r.log 2>&1 &
    sleep 1
    pgrep -f "proto-mask r" >/dev/null && echo r-alive || echo r-dead' </dev/null

scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru /mnt/f/Proto/tests/ceilremote.sh root@185.28.173.203:/tmp/ceilremote.sh </dev/null 2>&1 | tail -1

# sample FI cpu in background while the remote test runs
(ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 '
PID=$(pgrep -f "proto-mask x" | head -1)
A=$(awk "{print \$14+\$15}" /proc/$PID/stat 2>/dev/null)
sleep 25
B=$(awk "{print \$14+\$15}" /proc/$PID/stat 2>/dev/null)
echo "FI x cpu during load: $(( (B-A) * 100 / 2500 ))% of one core"' </dev/null 2>/dev/null > /tmp/fi-cpu.txt) &

ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 'sh /tmp/ceilremote.sh 2>&1' </dev/null
sleep 2
cat /tmp/fi-cpu.txt 2>/dev/null
echo driver-done
