#!/bin/bash
# Swap in the musl binary and restart everywhere; verify no loader errors.
timeout 40 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
mv /tmp/proto.new /opt/rdpi/proto
systemctl restart rdpi-x.service rdpi-x-tcp.service
sleep 1.5
systemctl is-active rdpi-x.service rdpi-x-tcp.service
journalctl -u rdpi-x-tcp -u rdpi-x --since "-1min" --no-pager 2>/dev/null | grep -c -i glibc
echo exit-clean-if-zero-above
'
echo ---RELAY---
timeout 40 ssh -i ~/.ssh/vpn-ru -o BatchMode=yes root@185.28.173.203 '
mv /tmp/proto.new /opt/rdpi/proto
systemctl restart rdpi-r.service rdpi-r-tcp.service
sleep 1.5
systemctl is-active rdpi-r.service rdpi-r-tcp.service
journalctl -u rdpi-r -u rdpi-r-tcp --since "-1min" --no-pager 2>/dev/null | grep -c -i glibc
echo relay-clean-if-zero-above
'
