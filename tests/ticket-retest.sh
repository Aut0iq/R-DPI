#!/bin/sh
ssh -i /root/.ssh/vpn-ru root@185.28.173.203 'python3 /tmp/udpblast.py recv 40002 > /tmp/blast-40002.log 2>&1 </dev/null &'
sleep 1
ts=$(TZ=Europe/Moscow date '+%Y-%m-%d %H:%M:%S MSK')
echo "re-test port=40002 rate=4Mbit/s payload=1280B start: $ts"
ssh -i /root/.ssh/vpn-fi root@2.26.142.242 'python3 /tmp/udpblast.py send 185.28.173.203 40002 4' 2>/dev/null
sleep 8
echo "   receiver: $(ssh -i /root/.ssh/vpn-ru root@185.28.173.203 'cat /tmp/blast-40002.log' 2>/dev/null)"
echo "--- mtr status:"
ssh -i /root/.ssh/vpn-fi root@2.26.142.242 'ls /tmp/mtr-done 2>/dev/null && echo fi-mtr-done || echo fi-mtr-running; ls -la /tmp/mtr-*.txt 2>/dev/null'
ls -la /tmp/mtr-home.txt 2>/dev/null && tail -3 /tmp/mtr-home.txt 2>/dev/null
