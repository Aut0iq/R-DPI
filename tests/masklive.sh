#!/bin/sh
# Live masked-cascade validation on production servers, spare ports.
# Cascade: WSL client -> RU:41901 -> FI:41902, full TLS shape + probe relay.
set -eu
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

ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 'pkill -f "proto-mask r" 2>/dev/null; rm -f /tmp/proto-mask /tmp/mt-r.key' || true
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 'pkill -f "proto-mask x" 2>/dev/null; rm -f /tmp/proto-mask /tmp/mt-x.key' || true

scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru /root/proto-mask root@185.28.173.203:/tmp/proto-mask
scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru /root/mt-keys/r.key root@185.28.173.203:/tmp/mt-r.key
scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi /root/proto-mask root@2.26.142.242:/tmp/proto-mask
scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi /root/mt-keys/x.key root@2.26.142.242:/tmp/mt-x.key

ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 '
    ip tuntap add dev rdpi9 mode tun 2>/dev/null
    ip link set dev rdpi9 mtu 1358 up
    ip addr add 10.77.9.1/30 dev rdpi9 2>/dev/null
    nohup /tmp/proto-mask x /tmp/mt-x.key 0.0.0.0:41902 rdpi9 10.77.9.2 --tcp --tls www.microsoft.com --cover www.microsoft.com:443 >/tmp/mask-x.log 2>&1 &
    sleep 1
    ss -tln | grep 41902 && echo x-listening'
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
    nohup /tmp/proto-mask r /tmp/mt-r.key 0.0.0.0:41901 2.26.142.242:41902 --tcp --tls www.microsoft.com --cover www.microsoft.com:443 >/tmp/mask-r.log 2>&1 &
    sleep 1
    ss -tln | grep 41901 && echo r-listening'
echo cascade-up
