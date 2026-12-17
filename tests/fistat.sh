#!/bin/sh
echo "== FI x services =="
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 '
systemctl is-active rdpi-x rdpi-x-tcp rdpi-net
ss -tlnp | grep 41002
ip -br addr | grep -E "rdpi" 
journalctl -u rdpi-x-tcp --since "-3 hours" --no-pager 2>&1 | tail -8
'
echo "== RU rdpi-r-tcp journal since morning =="
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
journalctl -u rdpi-r-tcp --since "-3 hours" --no-pager 2>&1 | tail -25
'
