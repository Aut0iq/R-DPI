#!/bin/sh
# sample FI x-test process cpu jiffies for 12 seconds + wall cpu count
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi root@2.26.142.242 '
PID=$(pgrep -f "proto-mask x" | head -1)
[ -n "$PID" ] || { echo no-x-proc; exit 0; }
PREV=$(awk "{print \$14+\$15}" /proc/$PID/stat)
sleep 12
NOW=$(awk "{print \$14+\$15}" /proc/$PID/stat)
DELTA=$((NOW - PREV))
echo "x cpu over 12s: $DELTA jiffies of 1200 total = $((DELTA * 100 / 1200))%"
' </dev/null 2>/dev/null
