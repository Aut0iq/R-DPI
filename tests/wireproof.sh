#!/bin/sh
# arm capture on RU:41001 — nohup so it survives ssh exit; no self-matching pkill
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203 '
  rm -f /tmp/wire.cap /tmp/cap.log
  nohup timeout 30 tcpdump -i any -c 60 -nn -w /tmp/wire.cap "tcp port 41001" >/tmp/cap.log 2>&1 &
  sleep 2
  ls -la /tmp/wire.cap 2>/dev/null && echo capture-armed || { echo cap-failed; cat /tmp/cap.log; }
' </dev/null
