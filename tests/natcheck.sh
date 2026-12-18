#!/bin/sh
ssh -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi root@2.26.142.242 '
  nft list ruleset 2>/dev/null | grep -A6 -i "nat\|masq" | head -20
  echo ---
  cat /proc/sys/net/ipv4/ip_forward
' </dev/null
