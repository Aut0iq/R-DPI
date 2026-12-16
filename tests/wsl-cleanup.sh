#!/bin/sh
# Test-only cleanup: remove the local verification artifacts from WSL.
systemctl disable --now rdpi-r.service rdpi-x.service 2>/dev/null
systemctl disable --now rdpi-net.service 2>/dev/null
rm -f /etc/systemd/system/rdpi-r.service /etc/systemd/system/rdpi-x.service /etc/systemd/system/rdpi-net.service
systemctl daemon-reload 2>/dev/null
systemctl reset-failed 2>/dev/null
nft delete table ip rdpi_x 2>/dev/null
nft delete table ip rdpi_smoke 2>/dev/null
ip link del rdpi0 2>/dev/null
ip rule del pref 1 to 192.168.31.10 lookup 100 2>/dev/null
ip route flush table 100 2>/dev/null
userdel -r rdpi-deploy 2>/dev/null
rm -f /etc/sudoers.d/rdpi-deploy
userdel rdpi 2>/dev/null
pkill -f '/opt/rdpi/proto' 2>/dev/null
rm -rf /opt/rdpi /root/rdpi-keys /root/rdpi-test-key /root/rdpi-test-key.pub /tmp/rdpi-test /root/x.log /root/r.log /root/relay.log /root/setup.sh
pkill -f 'udp-nat-relay' 2>/dev/null
pkill -f 'udp-listener' 2>/dev/null
pkill -f 'sshd -p 41922' 2>/dev/null
pkill -f '41922' 2>/dev/null
echo cleanup-done
