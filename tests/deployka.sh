#!/bin/sh
# Deploy keepalive-fixed proto binary to both servers and restart services
BIN=/mnt/f/Proto/target/x86_64-unknown-linux-musl/release/proto
ls -la $BIN || exit 1

echo "== upload to RU =="
scp -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru $BIN root@185.28.173.203:/tmp/proto.new </dev/null 2>&1 | tail -1
echo "== upload to FI =="
scp -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi $BIN root@2.26.142.242:/tmp/proto.new </dev/null 2>&1 | tail -1

echo "== install+restart RU =="
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
BINPATH=$(systemctl cat rdpi-r-tcp 2>/dev/null | grep -oE "/[^ ]+/proto" | head -1)
echo "binary path: $BINPATH"
chmod 755 /tmp/proto.new
mv /tmp/proto.new "$BINPATH"
systemctl restart rdpi-r rdpi-r-tcp
sleep 1
systemctl is-active rdpi-r rdpi-r-tcp
' </dev/null

echo "== install+restart FI =="
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 '
BINPATH=$(systemctl cat rdpi-x-tcp 2>/dev/null | grep -oE "/[^ ]+/proto" | head -1)
echo "binary path: $BINPATH"
chmod 755 /tmp/proto.new
mv /tmp/proto.new "$BINPATH"
systemctl restart rdpi-x rdpi-x-tcp
sleep 1
systemctl is-active rdpi-x rdpi-x-tcp
ss -tlnp | grep 41002
' </dev/null
