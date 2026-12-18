#!/bin/bash
# Copy feeder to relay and launch it there.
cat /mnt/f/Proto/tests/feeder.py | timeout 25 ssh -i ~/.ssh/vpn-ru -o BatchMode=yes root@185.28.173.203 'cat > /tmp/feeder.py; wc -c /tmp/feeder.py'
timeout 25 ssh -i ~/.ssh/vpn-ru -o BatchMode=yes root@185.28.173.203 '
if ss -tln | grep -q 4488; then echo ALREADY; else
  setsid nohup python3 /tmp/feeder.py > /tmp/feeder.log 2>&1 < /dev/null &
  sleep 1
fi
ss -tln | grep 4488 && echo RELAY-LISTENING
'
