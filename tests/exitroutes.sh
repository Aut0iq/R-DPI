#!/bin/bash
ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
echo ---ROUTES---
ip route show 2>/dev/null | grep -E "10.77" | head -8
echo ---RDPI1-FULL---
ip addr show rdpi1 2>/dev/null | head -4
echo ---NFT---
nft list ruleset 2>/dev/null | grep -E "10.77" | head -8
echo ---XLOGS---
journalctl -u rdpi-x-tcp -n 6 --no-pager 2>/dev/null | tail -6
echo ---XARGS---
systemctl cat rdpi-x-tcp.service 2>/dev/null | grep -E "ExecStart" | head -2
'
