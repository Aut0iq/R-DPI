#!/bin/sh
# Capture shaped traffic on RU and verify the TLS record structure.
out=$(ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 \
    'timeout 6 tcpdump -i any -c 3 -xx "tcp port 41901 and len larger 60" 2>/dev/null' | grep -o '0x[0-9a-f]*:.*' | head -4)
echo "$out"
echo "---"
# TLS records start: 16 03 01 (handshake) or 17 03 03 (application data)
if echo "$out" | grep -qE '16[ -]03[ -]01|17[ -]03[ -]03'; then
    echo "PASS: wire bytes carry TLS record headers"
else
    echo "checking raw patterns..."
    echo "$out" | grep -oE '(16 03 01|17 03 03)' | head -2
fi
