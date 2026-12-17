#!/bin/sh
# Test-only: fresh timed UDP measurements FI->RU for the hosting ticket.
FI="ssh -i /root/.ssh/vpn-fi -o ConnectTimeout=8 root@2.26.142.242"
RU="ssh -i /root/.ssh/vpn-ru -o ConnectTimeout=8 root@185.28.173.203"

round() {
    port=$1; rate=$2
    $RU "python3 /tmp/udpblast.py recv $port > /tmp/blast-$port.log 2>&1 </dev/null &"
    sleep 1
    ts=$(TZ=Europe/Moscow date '+%Y-%m-%d %H:%M:%S MSK')
    echo "== test port=$port rate=${rate}Mbit/s payload=1280B start: $ts"
    $FI "python3 /tmp/udpblast.py send 185.28.173.203 $port $rate" 2>/dev/null
    sleep 8
    echo "   receiver: $($RU cat /tmp/blast-$port.log 2>/dev/null)"
}

round 40001 8
round 40002 4
round 40003 2
echo TICKET-MEASURE-DONE
