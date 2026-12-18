#!/bin/bash
# Bulk throughput test: exit server feeds 30MiB over nc, phone downloads through tunnel.
ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
pkill -f "nc -l.*4488" 2>/dev/null
( dd if=/dev/zero bs=1M count=30 2>/dev/null | timeout 60 nc -l -p 4488 -q 2 >/dev/null 2>&1 ) &
echo listener-up
'
