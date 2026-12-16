#!/bin/sh
# Test-only teardown of the manual smoke environment before the SSH install test.
pkill -f 'proto x /root' 2>/dev/null
pkill -f 'proto r /root' 2>/dev/null
sleep 0.5
ip link del rdpi0 2>/dev/null
nft delete table ip rdpi_smoke 2>/dev/null
echo teardown-done
