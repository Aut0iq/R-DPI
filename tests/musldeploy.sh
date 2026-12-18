#!/bin/bash
# Deploy the static musl build to both servers, restart, verify clean startup.
set -e
md5sum /mnt/f/Proto/target/x86_64-unknown-linux-musl/release/proto | cut -c1-32

for spec in "vpn-fi 2.26.142.242 x" "vpn-ru 185.28.173.203 r"; do
  set -- $spec; key=$1; host=$2; role=$3
  echo "== $host ($role)"
  cat /mnt/f/Proto/target/x86_64-unknown-linux-musl/release/proto | timeout 90 ssh -i ~/.ssh/$key -o BatchMode=yes root@$host 'cat > /tmp/proto.new; chmod 755 /tmp/proto.new; md5sum /tmp/proto.new | cut -c1-32'
done
echo COPIED
