#!/bin/sh
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203 '
  which tcpdump || echo NO-TCPDUMP
  cat /tmp/cap.log 2>/dev/null | head -3
  ls -la /tmp/wire.cap 2>/dev/null || echo no-cap-file
' </dev/null
