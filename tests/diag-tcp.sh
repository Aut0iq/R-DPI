#!/bin/sh
# TCP diagnostics on RU server
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
echo "== listeners =="
ss -tlnp | grep 4100
echo "== services =="
systemctl is-active rdpi-r rdpi-x rdpi-r-tcp rdpi-x-tcp
echo "== rdpi-r-tcp recent =="
journalctl -u rdpi-r-tcp --since "-60 min" --no-pager | tail -12
echo "== rdpi-x-tcp recent =="
journalctl -u rdpi-x-tcp --since "-60 min" --no-pager | tail -8
echo "== nft input chain =="
nft list chain inet rdpi input 2>/dev/null | head -20
nft list ruleset 2>/dev/null | grep -E "4100|tcp dport|udp dport" | head -15
echo "== hoster firewall hint: iptables =="
iptables -L INPUT -n 2>/dev/null | head -8
'
echo "== external probe from FI =="
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 '
timeout 5 bash -c "echo > /dev/tcp/185.28.173.203/41001" && echo "TCP 41001 open from FI" || echo "TCP 41001 CLOSED/FILTERED from FI"
timeout 5 bash -c "echo > /dev/tcp/185.28.173.203/41002" && echo "TCP 41002 open from FI" || echo "TCP 41002 closed/filtered from FI (ok if bound to R only)"
' 2>&1
