#!/bin/sh
# Adds the rdpi1 tun + rules for the TCP exit transport on the FI exit server.
set -eu
wan=$(ip -4 route show default | awk '{for(i=1;i<NF;i++) if($i=="dev"){print $(i+1);exit}}')
echo "wan=$wan"

if ! ip link show dev rdpi1 >/dev/null 2>&1; then
    ip tuntap add dev rdpi1 mode tun user rdpi
fi
if ! ip -4 addr show dev rdpi1 | grep -q 'inet 10\.77\.1\.1/30 '; then
    ip addr add 10.77.1.1/30 dev rdpi1
fi
ip link set dev rdpi1 mtu 1280 up

if ! nft list chain ip rdpi_x forward 2>/dev/null | grep -q 'oifname "rdpi1"'; then
    nft add rule ip rdpi_x input iifname rdpi1 drop
    nft add rule ip rdpi_x forward iifname rdpi1 oifname "$wan" ip saddr 10.77.1.2 ct state '{ new, established, related }' accept
    nft add rule ip rdpi_x forward iifname "$wan" oifname rdpi1 ip daddr 10.77.1.2 ct state '{ established, related }' accept
    nft add rule ip rdpi_x postrouting iifname rdpi1 oifname "$wan" ip saddr 10.77.1.2 masquerade
    echo nft-rdpi1-rules-added
fi

if nft list chain ip filter FORWARD 2>/dev/null | grep -q 'policy drop'; then
    if ! nft list chain ip filter FORWARD 2>/dev/null | grep -q 'iifname "rdpi1"'; then
        nft insert rule ip filter FORWARD iifname rdpi1 oifname "$wan" ip saddr 10.77.1.2 ct state '{ new, established, related }' accept
        nft insert rule ip filter FORWARD iifname "$wan" oifname rdpi1 ip daddr 10.77.1.2 ct state '{ established, related }' accept
        echo docker-forward-rdpi1-added
    fi
fi

sed -i 's|^ExecStart=/opt/rdpi/proto x /opt/rdpi/x.key .*|ExecStart=/opt/rdpi/proto x /opt/rdpi/x.key 0.0.0.0:41002 rdpi1 10.77.1.2 --tcp|' /etc/systemd/system/rdpi-x-tcp.service
grep ExecStart /etc/systemd/system/rdpi-x-tcp.service
systemctl daemon-reload
systemctl start rdpi-x-tcp.service
sleep 1
systemctl is-active rdpi-x-tcp.service
ss -lnt | grep 41002 || echo "tcp-41002-missing"
