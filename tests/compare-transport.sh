#!/bin/sh
# Compares UDP vs TCP cascade transports under emulated network conditions.
# Runs fully isolated netns tests; prints one throughput line per combination.
set -eu
here=$(dirname "$(realpath "$0")")
bin=$(realpath "${1:-$here/../target/release/proto}")
log=$(mktemp)
trap 'rm -f "$log"' EXIT
failed=0

run() {
    mode=$1; netem=$2; size=$3
    if [ "$mode" = tcp ]; then export MODE=--tcp; else unset MODE; fi
    if [ "$netem" = clean ]; then unset NETEM; else export NETEM="$netem"; fi
    export SIZE="$size"
    if out=$(timeout 300 sh "$here/netns-speed.sh" "$bin" 2>"$log") &&
       line=$(printf '%s\n' "$out" | grep throughput); then
        echo "RESULT $mode/$netem: $line"
    else
        echo "RESULT $mode/$netem: FAIL-OR-TIMEOUT"
        failed=1
        tail -4 "$log" | sed 's/^/  err: /'
    fi
}

run tcp clean 3
run udp clean 3
run tcp hoster 3
run udp hoster 3
echo COMPARE-DONE
exit "$failed"
