#!/bin/sh
# Compares UDP vs TCP cascade transports under emulated network conditions.
# Runs fully isolated netns tests; prints one throughput line per combination.
sed 's/\r$//' /mnt/f/Proto/tests/netns-speed.sh > /tmp/netns-speed.sh
cp /mnt/f/Proto/target/release/proto /tmp/proto-tcptest || exit 1

run() {
    mode=$1; netem=$2; size=$3
    if [ "$mode" = tcp ]; then export MODE=--tcp; else unset MODE; fi
    export NETEM="$netem" SIZE="$size"
    out=$(timeout 300 sh /tmp/netns-speed.sh /tmp/proto-tcptest 2>/tmp/cmp-err.log)
    line=$(echo "$out" | grep throughput || true)
    if [ -n "$line" ]; then
        echo "RESULT $mode/$netem: $line"
    else
        echo "RESULT $mode/$netem: FAIL-OR-TIMEOUT"
        tail -4 /tmp/cmp-err.log | sed 's/^/  err: /'
    fi
}

run tcp clean 3
run udp clean 3
run tcp hoster 3
run udp hoster 3
echo COMPARE-DONE
