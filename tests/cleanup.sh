#!/bin/bash
# Remove test client and feeder processes everywhere.
pkill -f "proto c /root/c-prod" 2>/dev/null
sleep 0.3
ip link del proto9 2>/dev/null
echo wsl-clean
timeout 25 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 'kill $(pgrep -f "python3 /tmp/feeder") 2>/dev/null; echo exit-feeder-clean'
timeout 25 ssh -i ~/.ssh/vpn-ru -o BatchMode=yes root@185.28.173.203 'kill $(pgrep -f "python3 /tmp/feeder") 2>/dev/null; echo relay-feeder-clean'
echo CLEANUP-DONE
