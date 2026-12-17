#!/bin/sh
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
echo "== sockets 41001/41002 =="
ss -tnp -o | grep -E "4100[12]" | head -8
echo "== upstream tcpinfo =="
ss -tni dst 2.26.142.242 2>/dev/null | head -14
' </dev/null
