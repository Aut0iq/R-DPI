#!/bin/sh
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
echo "== unit files =="
ls -la /etc/systemd/system/ | grep -iE "rdpi|proto"
echo "== rdpi dirs =="
ls -la /etc/rdpi 2>/dev/null || echo "no /etc/rdpi"
ls -la /opt/rdpi 2>/dev/null || echo "no /opt/rdpi"
echo "== r-tcp unit content =="
cat /etc/systemd/system/rdpi-r-tcp.service 2>/dev/null
echo "== r unit content =="
cat /etc/systemd/system/rdpi-r.service 2>/dev/null | head -20
echo "== binaries =="
ls -la /usr/local/bin/proto* 2>/dev/null; ls -la /usr/local/bin/rdpi* 2>/dev/null
echo "== keys =="
ls -la /etc/rdpi/keys 2>/dev/null || find /etc /root /opt -maxdepth 3 -name "*.key" 2>/dev/null | head
'
