#!/bin/sh
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
pkill -f "tcpdum[p]" 2>/dev/null
nohup timeout 360 tcpdump -i any -s 128 -w /tmp/tcp41001.pcap tcp port 41001 >/dev/null 2>&1 </dev/null &
sleep 1
pgrep -f "tcpdum[p]" >/dev/null && echo "ru tcpdump running" || echo "ru tcpdump FAILED"
' </dev/null
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 '
pkill -f "tcpdum[p]" 2>/dev/null
nohup timeout 360 tcpdump -i any -s 128 -w /tmp/tcp41002.pcap tcp port 41002 >/dev/null 2>&1 </dev/null &
sleep 1
pgrep -f "tcpdum[p]" >/dev/null && echo "fi tcpdump running" || echo "fi tcpdump FAILED"
' </dev/null
