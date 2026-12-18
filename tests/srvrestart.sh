#!/bin/bash
# Swap binary into place and restart rdpi services on both hosts, then verify.
timeout 40 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
mv /tmp/proto.new /opt/rdpi/proto
systemctl restart rdpi-x.service rdpi-x-tcp.service
sleep 1.5
systemctl is-active rdpi-x.service rdpi-x-tcp.service
journalctl -u rdpi-x-tcp -n 2 --no-pager 2>/dev/null | tail -2
'
echo ---RELAY---
timeout 40 ssh -i ~/.ssh/vpn-ru -o BatchMode=yes root@185.28.173.203 '
mv /tmp/proto.new /opt/rdpi/proto
systemctl restart rdpi-r.service rdpi-r-tcp.service
sleep 1.5
systemctl is-active rdpi-r.service rdpi-r-tcp.service
journalctl -u rdpi-r-tcp -n 2 --no-pager 2>/dev/null | tail -2
'
echo RESTART-DONE
