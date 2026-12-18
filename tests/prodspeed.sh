#!/bin/bash
# Throughput through the production tunnel, TCP-TLS mode.
echo "--- download 20MB through tunnel:"
timeout 40 curl -s --interface proto9 -o /dev/null -w "down: %{speed_download} B/s in %{time_total}s\n" -m 30 "https://speed.cloudflare.com/__down?bytes=20000000"
echo "--- upload 5MB through tunnel:"
dd if=/dev/zero of=/tmp/up5.bin bs=1M count=5 2>/dev/null
timeout 40 curl -s --interface proto9 -o /dev/null -w "up: %{speed_upload} B/s in %{time_total}s\n" -m 30 -T /tmp/up5.bin "https://speed.cloudflare.com/__up"
echo SPEED-DONE
