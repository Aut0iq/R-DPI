#!/bin/bash
timeout 35 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
nft insert rule inet filter input tcp dport 4488 counter 2>/dev/null && echo rule-in || echo rule-fail
nft insert rule inet filter input ip saddr 10.77.1.2 counter 2>/dev/null && echo rule2-in
sleep 8
echo ---COUNTERS---
nft list chain inet filter input 2>/dev/null | grep -m3 counter
echo ---INPUT-FULL---
nft list chain inet filter input 2>/dev/null | wc -l
nft delete rule inet filter input tcp dport 4488 counter 2>/dev/null
nft delete rule inet filter input ip saddr 10.77.1.2 counter 2>/dev/null
'
