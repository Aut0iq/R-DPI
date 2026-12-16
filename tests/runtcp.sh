#!/bin/sh
set -eu
cp /mnt/f/Proto/target/release/proto /tmp/proto-tcptest 2>/dev/null || cp /mnt/f/Proto/dist/proto-linux-amd64 /tmp/proto-tcptest
sed 's/\r$//' /mnt/f/Proto/tests/netns-speed.sh > /tmp/netns-speed.sh
export MODE=--tcp
timeout 90 sh /tmp/netns-speed.sh /tmp/proto-tcptest 2>/tmp/netns-err.log | grep -E 'throughput|PASS|received' || true
echo ---err:
tail -6 /tmp/netns-err.log