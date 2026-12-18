#!/bin/bash
host=185.28.173.203
ssh -i ~/.ssh/vpn-ru -o BatchMode=yes root@$host '
echo ---UNITS---
systemctl cat rdpi-r.service 2>/dev/null | grep -E "ExecStart|Environment" | head -6
systemctl cat rdpi-r-tcp.service 2>/dev/null | grep -E "ExecStart|Environment" | head -6
echo ---CONFIGS---
ls /etc/rdpi /opt/rdpi 2>/dev/null | head -10
cat /etc/rdpi/*.env /opt/rdpi/*.env 2>/dev/null | sed "s/KEY=.*/KEY=<redacted>/" | head -14
'
