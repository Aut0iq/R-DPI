#!/bin/sh
echo '-- RU:'
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203 'ps aux | grep "rdpi/proto" | grep -v grep' </dev/null 2>/dev/null
echo '-- FI:'
ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi root@2.26.142.242 'ps aux | grep "rdpi/proto" | grep -v grep' </dev/null 2>/dev/null
