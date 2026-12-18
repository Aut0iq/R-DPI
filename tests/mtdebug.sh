#!/bin/sh
# restart test cascade pieces and probe traffic hop by hop
set -u
# restart server pieces (they were cleaned up)
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 '
    ip tuntap add dev rdpi9 mode tun 2>/dev/null
    ip link set dev rdpi9 mtu 1358 up
    ip addr add 10.77.9.1/30 dev rdpi9 2>/dev/null
    pgrep -f "proto-mask x" >/dev/null || nohup /tmp/proto-mask x /tmp/mt-x.key 0.0.0.0:41902 rdpi9 10.77.9.2 --tcp >/tmp/mt-x.log 2>&1 &
    sleep 1
    pgrep -f "proto-mask x" >/dev/null && echo x-alive' </dev/null
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
    pgrep -f "proto-mask r" >/dev/null || nohup /tmp/proto-mask r /tmp/mt-r.key 0.0.0.0:41901 2.26.142.242:41902 --tcp >/tmp/mt-r.log 2>&1 &
    sleep 1
    pgrep -f "proto-mask r" >/dev/null && echo r-alive' </dev/null

# wsl client
pkill -f 'proto-mask c' 2>/dev/null; sleep 0.5
ip link del proto9 2>/dev/null
ip tuntap add dev proto9 mode tun user root
ip link set dev proto9 mtu 1280 up
ip addr add 10.77.9.2/30 dev proto9 2>/dev/null
nohup /root/proto-mask c /root/mt-c.key 185.28.173.203:41901 proto9 10.77.9.2 --tcp > /root/protoc9.log 2>&1 &
sleep 4
head -1 /root/protoc9.log
echo '-- wsl tun:'
ip addr show proto9 | head -3
echo '-- ping test with counters:'
ip -s link show proto9 | grep -A2 'RX\|TX' | head -4
ping -c 3 -W 2 -I proto9 10.77.9.1 2>&1 | tail -2
echo '-- ping the tun endpoint of X directly (10.77.9.1):'
ip -s link show proto9 | tail -4
echo debug-done
