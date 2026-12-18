#!/bin/bash
host=2.26.142.242
for k in vpn-ru vpn-pl vpn-fi; do
  out=$(timeout 10 ssh -i ~/.ssh/$k -o BatchMode=yes -o StrictHostKeyChecking=accept-new root@$host 'echo CONNECTED' 2>&1 | head -1)
  echo "$k: $out"
  if [ "$out" = CONNECTED ]; then
    echo ---SERVICES---
    ssh -i ~/.ssh/$k -o BatchMode=yes root@$host '
systemctl list-units --type=service --state=running 2>/dev/null | grep -i -E "rdpi|proto" | head -5
echo ---UNITS---
systemctl cat rdpi-x.service rdpi-x-tcp.service 2>/dev/null | grep ExecStart | head -4
echo ---BINARY---
ls -la /opt/rdpi/proto 2>/dev/null
echo ---TUNS---
ip -brief addr show 2>/dev/null | grep -E "rdpi|tun" | head -5
echo ---V6---
ip -6 addr show dev $(ip -o link | grep -oP "^\d+: \K(e(th|ns|np)[^:@]*)" | head -1) 2>/dev/null | grep inet6 | head -2
'
    break
  fi
done
