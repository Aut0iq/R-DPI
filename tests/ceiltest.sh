#!/bin/sh
# Throughput ceiling test: spare-port cascade (raw TCP), WSL client, load + CPU sampling
set -u
cd /mnt/f/Proto

if [ ! -f /root/mt-keys/c.key ]; then
    rm -rf /root/mt-keys
    /root/proto-mask init /root/mt-keys 2>/dev/null || {
        cp target/x86_64-unknown-linux-musl/release/proto /root/proto-mask
        rm -rf /root/mt-keys
        /root/proto-mask init /root/mt-keys
    }
fi
cp target/x86_64-unknown-linux-musl/release/proto /root/proto-mask

# clean previous test instances
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 'pkill -f "proto-mask r" 2>/dev/null; exit 0' </dev/null || true
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 'pkill -f "proto-mask x" 2>/dev/null; exit 0' </dev/null || true

scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru /root/proto-mask root@185.28.173.203:/tmp/proto-mask </dev/null 2>&1 | tail -1
scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru /root/mt-keys/r.key root@185.28.173.203:/tmp/mt-r.key </dev/null 2>&1 | tail -1
scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi /root/proto-mask root@2.26.142.242:/tmp/proto-mask </dev/null 2>&1 | tail -1
scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi /root/mt-keys/x.key root@2.26.142.242:/tmp/mt-x.key </dev/null 2>&1 | tail -1

ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 '
    ip tuntap add dev rdpi9 mode tun 2>/dev/null
    ip link set dev rdpi9 mtu 1358 up
    ip addr add 10.77.9.1/30 dev rdpi9 2>/dev/null
    nohup /tmp/proto-mask x /tmp/mt-x.key 0.0.0.0:41902 rdpi9 10.77.9.2 --tcp >/tmp/mt-x.log 2>&1 &
    sleep 1
    ss -tln | grep 41902 >/dev/null && echo x-listening' </dev/null
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
    nohup /tmp/proto-mask r /tmp/mt-r.key 0.0.0.0:41901 2.26.142.242:41902 --tcp >/tmp/mt-r.log 2>&1 &
    sleep 1
    ss -tln | grep 41901 >/dev/null && echo r-listening' </dev/null

# wsl client
cp /root/mt-keys/c.key /root/mt-c.key
pkill -f 'proto-mask c' 2>/dev/null; sleep 0.5
ip link del proto9 2>/dev/null
ip tuntap add dev proto9 mode tun user root
ip link set dev proto9 mtu 1280 up
ip addr add 10.77.9.2/30 dev proto9 2>/dev/null
nohup /root/proto-mask c /root/mt-c.key 185.28.173.203:41901 proto9 10.77.9.2 --tcp > /root/protoc9.log 2>&1 &
sleep 4
echo '-- client:'
head -1 /root/protoc9.log
ping -c 2 -W 2 -I proto9 1.1.1.1 >/dev/null 2>&1 && echo 'ping OK' || echo 'ping FAIL'

# download in background, sample CPU on both servers meanwhile
(curl -s --interface proto9 -o /dev/null -w 'speed: %{speed_download} B/s\n' -m 30 'https://speed.cloudflare.com/__down?bytes=80000000' > /root/dl-result.txt 2>&1) &

echo '-- cpu during download (1 sample/sec, 8s):'
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 'for i in 1 2 3 4 5 6 7 8; do ps -o %cpu= -p $(pgrep -f "proto-mask r" | head -1) 2>/dev/null; sleep 1; done' </dev/null 2>&1 | tr "\n" " " | sed 's/^/RU cpu%: /'; echo
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 'for i in 1 2 3 4 5 6 7 8; do ps -o %cpu= -p $(pgrep -f "proto-mask x" | head -1) 2>/dev/null; sleep 1; done' </dev/null 2>&1 | tr "\n" " " | sed 's/^/FI cpu%: /'; echo

sleep 6
echo '-- result:'
cat /root/dl-result.txt

# cleanup
pkill -f 'proto-mask c' 2>/dev/null
ip link del proto9 2>/dev/null
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 'pkill -f "proto-mask r" 2>/dev/null; exit 0' </dev/null || true
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 'pkill -f "proto-mask x" 2>/dev/null; exit 0' </dev/null || true
echo ceiltest-done
