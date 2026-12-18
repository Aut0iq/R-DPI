#!/bin/sh
echo '-- wsl client log:'
cat /root/protoc9.log 2>/dev/null | head -8
echo '-- FI x log:'
ssh -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi root@2.26.142.242 'cat /tmp/mt-x.log 2>/dev/null | head -8; echo "-- tun:"; ip addr show rdpi9 2>/dev/null | head -4; echo "-- proc:"; pgrep -af proto-mask | head -2' </dev/null
echo '-- RU r log:'
ssh -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203 'cat /tmp/mt-r.log 2>/dev/null | head -8; pgrep -af proto-mask | head -2' </dev/null
