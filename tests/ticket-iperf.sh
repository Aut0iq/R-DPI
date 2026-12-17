#!/bin/sh
# Test-only: iperf3 UDP+TCP measurements FI->RU for the hosting ticket.
ssh -i /root/.ssh/vpn-ru root@185.28.173.203 'pkill iperf3 2>/dev/null; iperf3 -s -D 2>/dev/null; echo server-up'
sleep 1
ts=$(TZ=Europe/Moscow date '+%Y-%m-%d %H:%M:%S MSK')
echo "== iperf3 UDP start: $ts (20 Mbit/s target, 1280-byte datagrams, 5s, FI->RU, port 5201)"
ssh -i /root/.ssh/vpn-fi root@2.26.142.242 'iperf3 -c 185.28.173.203 -u -b 20M -l 1280 -t 5 2>&1 | grep -E "receiver|sender|Loss|%" | tail -4'
ts=$(TZ=Europe/Moscow date '+%Y-%m-%d %H:%M:%S MSK')
echo "== iperf3 TCP start: $ts (control, same path)"
ssh -i /root/.ssh/vpn-fi root@2.26.142.242 'iperf3 -c 185.28.173.203 -t 5 2>&1 | grep -E "receiver|sender" | tail -2'
ssh -i /root/.ssh/vpn-ru root@185.28.173.203 'pkill iperf3 2>/dev/null; echo server-stopped'
echo IPERF-DONE
