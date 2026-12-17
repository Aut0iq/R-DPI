#!/bin/sh
# Test-only: mtr runs on FI toward RU for the hosting ticket.
mtr -rwzc 500 -i 0.5 185.28.173.203 > /tmp/mtr-icmp.txt 2>&1
mtr -rwzc 500 -i 0.5 --udp 185.28.173.203 > /tmp/mtr-udp.txt 2>&1
echo done > /tmp/mtr-done
