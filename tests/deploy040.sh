#!/bin/sh
# deploy 0.4.0 musl binary: RU relay (185.28.173.203) + X exit (2.26.142.242)
set -e
scp -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru /root/proto-040 root@185.28.173.203:/tmp/proto.new </dev/null 2>&1 | tail -1
scp -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi /root/proto-040 root@2.26.142.242:/tmp/proto.new </dev/null 2>&1 | tail -1

echo "== RU =="
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203 '
chmod 755 /tmp/proto.new
mv /tmp/proto.new /opt/rdpi/proto
systemctl restart rdpi-r-tcp
sleep 1
systemctl is-active rdpi-r-tcp
sha256sum /opt/rdpi/proto
' </dev/null 2>&1

echo "== X =="
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi root@2.26.142.242 '
chmod 755 /tmp/proto.new
mv /tmp/proto.new /opt/rdpi/proto
systemctl restart rdpi-x-tcp
sleep 1
systemctl is-active rdpi-x-tcp
sha256sum /opt/rdpi/proto
' </dev/null 2>&1
echo deploy-done
