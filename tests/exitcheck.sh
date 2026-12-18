#!/bin/bash
timeout 30 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
echo ---TCP-SVC---
systemctl status rdpi-x-tcp --no-pager 2>/dev/null | head -6
echo ---UDP-SVC---
systemctl status rdpi-x --no-pager 2>/dev/null | head -6
echo ---CRASHES---
journalctl -u rdpi-x-tcp -u rdpi-x --since "-3min" --no-pager 2>/dev/null | grep -i -E "glibc|error|panic" | tail -4
echo ---GLIBC---
ldd --version | head -1
'
