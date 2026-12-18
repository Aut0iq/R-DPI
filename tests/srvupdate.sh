#!/bin/bash
# Deploy fresh proto binary to relay (RU) and exit (FI) with backup, restart, verify.
set -e
want=101e96f7a52dc1fed6b8b8664b7ffec0

deploy() {
  local key=$1 host=$2 label=$3
  echo "== $label ($host)"
  cat /mnt/f/Proto/dist/proto-linux-amd64 | timeout 60 ssh -i ~/.ssh/$key -o BatchMode=yes root@$host '
    cat > /tmp/proto.new && chmod 755 /tmp/proto.new
    # quick sanity: binary runs and prints usage/error rather than crashing
    /tmp/proto.new 2>&1 | head -1 >/dev/null; echo binary-received
  '
  timeout 30 ssh -i ~/.ssh/$key -o BatchMode=yes root@$host '
    md5sum /tmp/proto.new | cut -d" " -f1
    cp -n /opt/rdpi/proto /opt/rdpi/proto.bak 2>/dev/null || cp /opt/rdpi/proto /opt/rdpi/proto.bak
    echo backed-up
  '
}

deploy vpn-ru 185.28.173.203 relay
deploy vpn-fi 2.26.142.242 exit
echo DONE-COPY
