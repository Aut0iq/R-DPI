#!/bin/bash
timeout 30 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
echo ---SELFTEST---
timeout 4 nc 2.26.142.242 4488 </dev/null 2>/dev/null | wc -c
echo ---RPFILTER---
cat /proc/sys/net/ipv4/conf/all/rp_filter /proc/sys/net/ipv4/conf/rdpi1/rp_filter 2>/dev/null
echo ---ROUTE-GET---
ip route get 10.77.1.2 2>/dev/null
echo ---CONNLISTEN---
ss -tln | grep 4488
'
