#!/bin/sh
BIN=/mnt/f/Proto/target/x86_64-unknown-linux-musl/release/proto
scp -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru $BIN root@185.28.173.203:/tmp/proto.new </dev/null 2>&1 | tail -1
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
chmod 755 /tmp/proto.new
mv /tmp/proto.new /opt/rdpi/proto
systemctl restart rdpi-r-tcp
sleep 1
systemctl is-active rdpi-r-tcp
' </dev/null
