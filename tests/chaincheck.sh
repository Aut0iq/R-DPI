#!/bin/sh
ssh -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi root@2.26.142.242 '
  nft list ruleset 2>/dev/null | grep -E "^[[:space:]]*chain" | head -12
' </dev/null
