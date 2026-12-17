#!/bin/sh
pkill -f '^/root/proto-mask' 2>/dev/null
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 'pkill -f "^/tmp/proto-mask"; rm -f /tmp/proto-mask /tmp/mt-r.key /tmp/mask-r.log /tmp/mask.pcap'
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 'pkill -f "^/tmp/proto-mask"; rm -f /tmp/proto-mask /tmp/mt-x.key /tmp/mask-x.log; ip link del rdpi9 2>/dev/null'
echo cleaned
echo "--- production state:"
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 'systemctl is-active rdpi-r rdpi-r-tcp'
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 'systemctl is-active rdpi-x rdpi-x-tcp'
