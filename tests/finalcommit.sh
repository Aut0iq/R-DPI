#!/bin/bash
export GIT_DISCOVERY_ACROSS_FILESYSTEM=1
cd /mnt/f/Proto
git add android/app/src/main/java/app/rdpi/TunnelService.kt linux/install.sh dist/proto-linux-amd64 .github/workflows/ci.yml .github/workflows/release.yml README.md tests/ 2>/dev/null
git reset -q tests/phone-base.apk tests/phone-ui.xml tests/phone-qr.png 2>/dev/null
git commit -q -F /tmp/cm2.txt
git log -1 --oneline
