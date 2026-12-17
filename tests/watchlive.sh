#!/bin/sh
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
date "+start %H:%M:%S"
timeout 75 journalctl -u rdpi-r-tcp -f --no-pager 2>/dev/null
date "+end %H:%M:%S"
' </dev/null
