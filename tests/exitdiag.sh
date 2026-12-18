#!/bin/bash
ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
echo ---LISTEN---
ss -tlnp 2>/dev/null | grep 4488
echo ---NFT-INPUT---
nft list chain inet filter input 2>/dev/null | head -10
nft list ruleset 2>/dev/null | grep -E "input|drop|reject" | head -8
echo ---RDPI1-RECENT---
timeout 8 tcpdump -i rdpi1 -c 6 -nn 2>&1 | head -8 &
TPID=$!
sleep 9
echo ---END---
'
