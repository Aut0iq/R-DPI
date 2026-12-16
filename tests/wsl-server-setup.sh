#!/bin/sh
# Test-only: bring up R and X inside WSL for the Android emulator smoke test.
# Everything stays inside the WSL network namespace; Windows is untouched.
set -eu
cd /root
rm -rf rdpi-keys rdpi-test.log
/mnt/f/Proto/dist/proto-linux-amd64 init /root/rdpi-keys
ip link del rdpi0 2>/dev/null || true
ip tuntap add dev rdpi0 mode tun user root
ip addr add 10.77.0.1/30 dev rdpi0 2>/dev/null || true
ip link set dev rdpi0 mtu 1280 up
sysctl -qw net.ipv4.ip_forward=1
nft list table ip rdpi_smoke >/dev/null 2>&1 && nft delete table ip rdpi_smoke
wan=$(ip -4 route show default | awk '{for(i=1;i<NF;i++) if($i=="dev"){print $(i+1);exit}}')
echo "wan=$wan"
nft -f - <<EOF
table ip rdpi_smoke {
    chain postrouting {
        type nat hook postrouting priority srcnat; policy accept;
        oifname "$wan" ip saddr 10.77.0.2 masquerade
    }
    chain forward {
        type filter hook forward priority filter; policy accept;
        ip saddr 10.77.0.2 ct state { new, established, related } accept
        ip daddr 10.77.0.2 ct state { established, related } accept
    }
}
EOF
pkill -f 'proto x /root' 2>/dev/null || true
pkill -f 'proto r /root' 2>/dev/null || true
sleep 0.3
nohup /mnt/f/Proto/dist/proto-linux-amd64 x /root/rdpi-keys/x.key 0.0.0.0:41002 rdpi0 10.77.0.2 >/root/x.log 2>&1 &
nohup /mnt/f/Proto/dist/proto-linux-amd64 r /root/rdpi-keys/r.key 0.0.0.0:41001 127.0.0.1:41002 >/root/r.log 2>&1 &
sleep 1
cat /root/x.log /root/r.log
echo "--- servers up"
python3 /mnt/f/Proto/linux/profile.py /root/rdpi-keys/c.key 192.168.31.10 --port 41001 --client 10.77.0.2
echo
