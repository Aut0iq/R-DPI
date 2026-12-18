#!/bin/bash
export GIT_DISCOVERY_ACROSS_FILESYSTEM=1
cd /mnt/f/Proto
echo ---0x100-HISTORY---
git log --format="%h %ad %s" --date=format:"%m-%d %H:%M" -S "0x100" -- android/app/src/main/java/app/rdpi/TunnelService.kt | head -4
echo ---INSTALL-RDPI1---
grep -n -B1 -A6 "rdpi1" linux/install.sh | head -30
echo ---TCPMODE-SERVER-PAIR---
grep -n -B2 -A8 "10.77" linux/install.sh | head -40
