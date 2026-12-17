#!/bin/sh
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203 \
  'journalctl -u rdpi-r-tcp --since "-8 min" --no-pager | grep -iE "session" | tail -8' </dev/null
