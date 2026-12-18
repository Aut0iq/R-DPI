#!/bin/bash
ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
echo ---UPLINK-V6---
ip -6 addr show scope global 2>/dev/null | grep -v deprecated | head -4
echo ---V6ROUTE---
ip -6 route show default 2>/dev/null | head -2
echo ---V6TEST---
ping6 -c 2 -W 2 2a02:6b8::2:242 2>&1 | tail -2
'
