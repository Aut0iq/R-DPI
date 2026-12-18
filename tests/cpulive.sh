#!/bin/sh
# precise cpu slice: jiffies delta over 15s wall on x-tcp (FI) and r-tcp (RU)
(ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203 '
P=2856412
A=$(awk "{print \$14+\$15}" /proc/$P/stat 2>/dev/null)
sleep 15
B=$(awk "{print \$14+\$15}" /proc/$P/stat 2>/dev/null)
echo "RU r-tcp: $(( (B-A) * 100 / 1500 ))% of 1 core"' </dev/null 2>/dev/null > /tmp/cpu-ru.txt) &
(ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi root@2.26.142.242 '
P=65439
A=$(awk "{print \$14+\$15}" /proc/$P/stat 2>/dev/null)
sleep 15
B=$(awk "{print \$14+\$15}" /proc/$P/stat 2>/dev/null)
echo "FI x-tcp: $(( (B-A) * 100 / 1500 ))% of 1 core"' </dev/null 2>/dev/null > /tmp/cpu-fi.txt) &
wait
cat /tmp/cpu-ru.txt /tmp/cpu-fi.txt
