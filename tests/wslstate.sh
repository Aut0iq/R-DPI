#!/bin/bash
echo ---PROTO-PROCS---
ps aux | grep -i proto | grep -v grep | head -6
echo ---LINKS---
ip -o link 2>/dev/null | grep -iE "proto|tun|amn" | head -6
echo ---DEFAULT-ROUTE---
ip route show default 2>/dev/null | head -3
echo ---ALL-NSLISTEN---
ss -tlnp 2>/dev/null | grep proto | head -3
echo ---WINDOWS-VPN-HINT---
cat /etc/resolv.conf 2>/dev/null | head -3
