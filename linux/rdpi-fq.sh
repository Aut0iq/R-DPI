#!/bin/sh
# Optional host-side queue on a dedicated TCP TUN, before encapsulation.
set -eu
export LC_ALL=C

usage() {
    echo "Usage: $0 start TUN KBIT_PER_SECOND | stop TUN" >&2
    exit 2
}

dev=${2-}
case "$dev" in ''|*[!a-zA-Z0-9_-]*) usage ;; esac
if ! ip -d link show dev "$dev" | grep -Eq '^[[:space:]]*tun type tun '; then
    echo "$dev is not a TUN device" >&2
    exit 1
fi

case "${1-}" in
    start)
        [ "$#" = 3 ] || usage
        rate=$3
        case "$rate" in ''|*[!0-9]*|0*) usage ;; esac
        # Never replace an active administrator queue, including rdpi-queue.
        tc qdisc add dev "$dev" root handle 771: htb default 1
        trap 'tc qdisc del dev "$dev" root handle 771: htb' EXIT
        trap 'exit 1' HUP INT TERM
        tc class add dev "$dev" parent 771: classid 771:1 htb \
            rate "${rate}kbit" burst 5k cburst 5k
        tc qdisc add dev "$dev" parent 771:1 handle 772: fq_codel \
            target 30ms interval 300ms limit 384 memory_limit 2mb
        trap - EXIT HUP INT TERM
        ;;
    stop)
        [ "$#" = 2 ] || usage
        # Check both handles and the parent before removing the hierarchy.
        state=$(tc qdisc show dev "$dev")
        echo "$state" | grep -q '^qdisc htb 771: root ' &&
            echo "$state" | grep -q '^qdisc fq_codel 772: parent 771:1 ' || {
                echo "R-DPI HTB/FQ-CoDel is not active on $dev" >&2
                exit 1
            }
        tc qdisc del dev "$dev" root handle 771: htb
        ;;
    *) usage ;;
esac
