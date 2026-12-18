#!/bin/bash
timeout 20 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
ip addr show scope global 2>/dev/null | grep -E "^[0-9]+:|inet " | head -16
'
