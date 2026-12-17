#!/bin/sh
# Production autodetect validation: raw TCP client AND TLS-shaped client
# must both establish sessions through the same listener (41001).
set -u
cp /mnt/f/Proto/.build/c-wsl.key /root/c.key
chmod 600 /root/c.key
cp /mnt/f/Proto/target/release/proto /root/proto-glibc 2>/dev/null || cp /mnt/f/Proto/dist/proto-linux-amd64 /root/proto-glibc

setup_tun() {
  ip link del proto1 2>/dev/null
  ip tuntap add dev proto1 mode tun user root
  ip link set dev proto1 mtu 1280 up
  ip addr add 10.77.1.2/30 dev proto1 2>/dev/null
}

stop_client() {
  pkill -f 'proto-glibc c' 2>/dev/null
  sleep 0.5
}

mark=$(date +%s)

echo '===== PHASE 1: raw TCP client ====='
stop_client
setup_tun
nohup /root/proto-glibc c /root/c.key 185.28.173.203:41001 proto1 10.77.1.2 --tcp > /root/protoc-raw.log 2>&1 &
sleep 4
ping -c 3 -W 2 -I proto1 1.1.1.1 >/dev/null 2>&1 && echo 'raw-tcp: PING OK' || echo 'raw-tcp: PING FAIL'
head -2 /root/protoc-raw.log

echo '===== PHASE 2: TLS-shaped client ====='
stop_client
ip link del proto1 2>/dev/null
setup_tun
nohup /root/proto-glibc c /root/c.key 185.28.173.203:41001 proto1 10.77.1.2 --tcp --tls invocation.ru > /root/protoc-tls.log 2>&1 &
sleep 4
ping -c 3 -W 2 -I proto1 1.1.1.1 >/dev/null 2>&1 && echo 'tls-tcp: PING OK' || echo 'tls-tcp: PING FAIL'
head -2 /root/protoc-tls.log

echo '===== server-side sessions since test start ====='
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203 \
  "journalctl -u rdpi-r-tcp --since '@$mark' --no-pager 2>/dev/null | grep -iE 'session|hello' | tail -6" </dev/null
stop_client
ip link del proto1 2>/dev/null
echo autodetect-test-done
