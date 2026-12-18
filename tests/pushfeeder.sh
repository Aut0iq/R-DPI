#!/bin/bash
# Copy feeder to exit and launch it detached.
cat /mnt/f/Proto/tests/feeder.py | timeout 25 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 'cat > /tmp/feeder.py; wc -c /tmp/feeder.py'
timeout 25 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 'pkill -f feeder.py 2>/dev/null; sleep 0.3; setsid nohup python3 /tmp/feeder.py > /tmp/feeder.log 2>&1 < /dev/null & sleep 1; ss -tln | grep 4488 && echo LISTENING; head -1 /tmp/feeder.log'
