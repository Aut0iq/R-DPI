#!/bin/bash
# Probe which ssh key fits the VPS and check daemon version/state.
host=185.28.173.203
for k in vpn-ru vpn-pl vpn-fi; do
  out=$(timeout 10 ssh -i ~/.ssh/$k -o BatchMode=yes -o StrictHostKeyChecking=accept-new root@$host 'echo CONNECTED' 2>&1 | head -1)
  echo "$k: $out"
  if [ "$out" = CONNECTED ]; then
    KEY=$k
    break
  fi
done
[ -z "$KEY" ] && { echo NO_KEY_FITS; exit 1; }
ssh -i ~/.ssh/$KEY -o BatchMode=yes root@$host '
echo ---SERVICES---
systemctl list-units --type=service --state=running 2>/dev/null | grep -i -E "rdpi|proto" | head -5
echo ---BINARY---
ls -la /usr/local/bin/proto /opt/rdpi/proto 2>/dev/null
md5sum /usr/local/bin/proto 2>/dev/null
echo ---TUN---
ip addr show 2>/dev/null | grep -A2 -E "rdpi|tun" | head -12
echo ---VERSION---
sha256sum /usr/local/bin/proto 2>/dev/null | cut -c1-16
'
