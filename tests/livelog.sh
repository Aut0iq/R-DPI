#!/bin/sh
echo "== RU time =="
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 'date +%H:%M:%S; echo "-- r-tcp last 25 --"; journalctl -u rdpi-r-tcp --since "-8 min" --no-pager | tail -25; echo "-- sockets --"; ss -tnp -o | grep -E "4100[12]" | head -6' </dev/null
echo "== FI x-tcp last 10 =="
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 'date +%H:%M:%S; journalctl -u rdpi-x-tcp --since "-8 min" --no-pager | tail -10; echo "-- listen --"; ss -tlnp | grep 41002' </dev/null
