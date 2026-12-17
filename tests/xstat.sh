#!/bin/sh
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
echo "== x-tcp status =="
systemctl status rdpi-x-tcp --no-pager -l 2>&1 | head -16
echo "== x status =="
systemctl status rdpi-x --no-pager -l 2>&1 | head -10
echo "== x-tcp journal 12h =="
journalctl -u rdpi-x-tcp --since "-12 hours" --no-pager 2>&1 | tail -15
echo "== x journal 12h =="
journalctl -u rdpi-x --since "-12 hours" --no-pager 2>&1 | tail -8
echo "== interfaces =="
ip -br addr | grep -E "rdpi|proto"
'
