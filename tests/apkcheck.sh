#!/bin/bash
cd /tmp && rm -rf apkx && mkdir apkx && cd apkx
unzip -o -q /mnt/f/Proto/tests/phone-base.apk "classes*.dex" 2>/dev/null
for d in classes*.dex; do
  echo "== $d: fd77 count: $(strings "$d" 2>/dev/null | grep -c fd77)"
done
echo ---NATIVE---
unzip -l /mnt/f/Proto/tests/phone-base.apk | grep -i "librdpi" | head -4
echo ---MANIFEST-DATE---
unzip -l /mnt/f/Proto/tests/phone-base.apk | head -6
