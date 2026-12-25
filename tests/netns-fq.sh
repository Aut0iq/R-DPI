#!/bin/sh
# Exercise ownership checks and rollback without access to the host interfaces.
set -eu
if [ "${1-}" != --isolated ]; then
    exec unshare --user --map-root-user --net --mount --pid --fork --mount-proc \
        sh "$(realpath "$0")" --isolated
fi
[ "$$" = 1 ] && [ "$(ip -o link show | wc -l)" = 1 ] || exit 1
mount -t tmpfs -o mode=0755 tmpfs /run
fq=$(dirname "$0")/../linux/rdpi-fq.sh
ip tuntap add dev test0 mode tun
ip link set test0 mtu 1280 up

reject() {
    if sh "$fq" "$@" >/dev/null 2>&1; then
        echo "Unexpected success: $*" >&2
        exit 1
    fi
}

reject start lo 5000
reject start test0 0
reject start test0 5mbit
reject stop test0
tc qdisc add dev test0 root handle 771: fq_codel
reject start test0 5000
reject stop test0
tc qdisc show dev test0 | grep -q '^qdisc fq_codel 771: root '
tc qdisc del dev test0 root handle 771: fq_codel

# Simulate an unavailable leaf qdisc after HTB and its class were added.
export REAL_TC=$(command -v tc)
cat >/run/tc <<'EOF'
#!/bin/sh
case "$*" in *"handle 772: fq_codel"*) exit 1 ;; esac
exec "$REAL_TC" "$@"
EOF
chmod +x /run/tc
PATH="/run:$PATH" reject start test0 5000
if tc qdisc show dev test0 | grep -q '771:'; then
    echo "Partial HTB configuration survived failure" >&2
    exit 1
fi

sh "$fq" start test0 5000
reject start test0 8000
tc class show dev test0 | grep -q 'rate 5Mbit'
sh "$fq" stop test0
reject stop test0
echo "FQ-PASS"
