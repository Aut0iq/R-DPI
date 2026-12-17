#!/bin/sh
# Test-only: independent-source measurements PL->RU for the hosting ticket.
PL="ssh -i /root/.ssh/vpn-pl -o ConnectTimeout=8 root@31.77.72.252"
RU="ssh -i /root/.ssh/vpn-ru -o ConnectTimeout=8 root@185.28.173.203"
$PL 'export DEBIAN_FRONTEND=noninteractive; apt-get -q update >/dev/null 2>&1; apt-get -qy install --no-install-recommends mtr-tiny iperf3 >/dev/null 2>&1; echo deps-ok'
scp -i /root/.ssh/vpn-pl /tmp/udpblast.py root@31.77.72.252:/tmp/udpblast.py 2>/dev/null

$RU 'python3 /tmp/udpblast.py recv 40005 > /tmp/blast-40005.log 2>&1 </dev/null &'
sleep 1
ts=$(TZ=Europe/Moscow date '+%Y-%m-%d %H:%M:%S MSK')
echo "== PL->RU blast port=40005 rate-label 8 (6250pps/64Mbit/s) payload=1280B start: $ts"
$PL 'python3 /tmp/udpblast.py send 185.28.173.203 40005 8' 2>/dev/null
sleep 8
echo "   receiver: $($RU cat /tmp/blast-40005.log 2>/dev/null)"

$RU 'pkill iperf3 2>/dev/null; iperf3 -s -D 2>/dev/null' 
sleep 1
ts=$(TZ=Europe/Moscow date '+%Y-%m-%d %H:%M:%S MSK')
echo "== PL->RU iperf3 UDP start: $ts (20M target, 1280B, 5s)"
$PL 'iperf3 -c 185.28.173.203 -u -b 20M -l 1280 -t 5 2>&1 | tail -4 | head -2'
$RU 'pkill iperf3 2>/dev/null'

ts=$(TZ=Europe/Moscow date '+%Y-%m-%d %H:%M:%S MSK')
echo "== PL->RU mtr start: $ts"
$PL 'mtr -rwzc 300 -i 0.5 185.28.173.203 2>&1'
echo TICKET-PL-DONE
