#!/bin/sh
sed 's/\r$//' /mnt/f/Proto/tests/netns-speed.sh > /tmp/netns-speed.sh
cp /mnt/f/Proto/target/release/proto /tmp/proto-tcptest 2>/dev/null
for m in udp tcp; do
    if [ "$m" = tcp ]; then export MODE=--tcp; else unset MODE; fi
    export NETEM='delay 85ms 5ms loss 1%'
    echo "== $m =="
    timeout 120 sh /tmp/netns-speed.sh /tmp/proto-tcptest 2>/dev/null | grep -E 'throughput' || echo TIMEOUT-OR-FAIL
done