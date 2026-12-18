#!/bin/bash
timeout 25 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
if ss -tln | grep -q 4488; then echo ALREADY-LISTENING; else
  setsid nohup python3 /tmp/feeder.py > /tmp/feeder.log 2>&1 < /dev/null &
  sleep 1
fi
ss -tln | grep 4488 && echo LISTENING-OK
head -2 /tmp/feeder.log 2>/dev/null
'
