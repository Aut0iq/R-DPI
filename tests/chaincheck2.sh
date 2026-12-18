#!/bin/sh
ssh -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi root@2.26.142.242 '
  nft list ruleset 2>/dev/null | grep -B1 -E "chain forward \{" | head -4
  echo ---
  nft list ruleset 2>/dev/null | grep -E "^table" | head -6
' </dev/null
