#!/bin/bash
# Enable the DNS resolver on the exit (UDP service), then verify.
timeout 40 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
grep ExecStart /etc/systemd/system/rdpi-x.service | head -1
sed -i "s|rdpi0 10.77.0.2|rdpi0 10.77.0.2 --dns 1.1.1.1:53|" /etc/systemd/system/rdpi-x.service
grep ExecStart /etc/systemd/system/rdpi-x.service | head -1
systemctl daemon-reload
systemctl restart rdpi-x.service
sleep 1
systemctl is-active rdpi-x.service
'
echo X-DNS-DONE
