#!/bin/bash
timeout 30 ssh -i ~/.ssh/vpn-fi -o BatchMode=yes root@2.26.142.242 '
timeout 10 tcpdump -i rdpi1 -nn port 4488 2>/dev/null | head -14
echo CAPTURE-END
'
