#!/bin/bash
timeout 30 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
echo 1 > /proc/sys/net/ipv4/conf/all/log_martians 2>/dev/null
echo 1 > /proc/sys/net/ipv4/conf/rdpi1/log_martians 2>/dev/null
dmesg -C 2>/dev/null
sleep 7
echo ---DMESG---
dmesg 2>/dev/null | tail -6
echo ---NSTAT-TCP---
nstat -az 2>/dev/null | grep -i -E "tcpinerr|tcphdr" | head -4
echo 0 > /proc/sys/net/ipv4/conf/all/log_martians 2>/dev/null
'
