#!/bin/sh
# Invoked from a private staging directory by the Android SSH client.
set -eu
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
base=/opt/rdpi
units=/etc/systemd/system
action=${1:-}
role=${2:-}
peer=${3:-}
mask=${4:-}
cover=${5:-}
case "$mask" in ''|tls|probe) ;; *) exit 40 ;; esac
if [ "$mask" != "" ]; then
    case "$cover" in *[!a-z0-9.-]*|'') exit 40 ;; esac
    [ "${#cover}" -le 253 ] || exit 40
fi
case "$action" in check|apply) ;; *) exit 40 ;; esac
case "$role" in
    r) roles=r ;;
    x) roles=x ;;
    both) roles="x r"; [ "$peer" = 127.0.0.1 ] || exit 40 ;;
    *) exit 40 ;;
esac
case "$peer" in ''|*[!0-9.]*) exit 40 ;; esac
printf '%s\n' "$peer" | awk -F. 'NF!=4 {exit 1} {for(i=1;i<=4;i++) if($i=="" || $i>255) exit 1}' || exit 40
[ "$(id -u)" = 0 ] || exit 41
[ "$(uname -m)" = x86_64 ] && [ -f /etc/debian_version ] && [ -d /run/systemd/system ] || exit 42
if [ "$role" != r ]; then
    [ -c /dev/net/tun ] || exit 43
fi
for part in $roles; do
    [ "$(wc -c < "$part.key")" -eq 81 ] && [ "$(head -c 1 "$part.key")" = "$part" ] || exit 44
done

fresh=yes
if [ -e "$base" ] || [ -L "$base" ]; then
    # Retrying the same deployment must never rotate a working node's keys.
    [ ! -L "$base" ] && [ -f "$base/deployment" ] &&
        [ "$(cat "$base/deployment")" = "$role $peer" ] || exit 45
    for part in $roles; do
        cmp -s "$part.key" "$base/$part.key" || exit 45
    done
    fresh=no
else
    if getent passwd rdpi >/dev/null || getent group rdpi >/dev/null; then exit 45; fi
    for name in r x net; do
        if systemctl cat "rdpi-$name.service" >/dev/null 2>&1; then exit 45; fi
    done
    if [ "$role" != r ]; then
        [ ! -e /sys/class/net/rdpi0 ] || exit 45
        if command -v nft >/dev/null && nft list table ip rdpi_x >/dev/null 2>&1; then exit 45; fi
    fi
fi
[ "$action" = apply ] || exit 0

if [ "$fresh" = yes ]; then
    [ -s proto ] && [ -s exit.nft ] || exit 44
    if [ "$role" != r ] && { ! command -v ip >/dev/null || ! command -v nft >/dev/null; }; then
        export DEBIAN_FRONTEND=noninteractive
        apt-get -q update && apt-get -qy install --no-install-recommends iproute2 nftables || exit 46
    fi
    if [ "$role" != r ]; then
        if ip -4 route show | grep -q '^10\.77\.0\.0/30 '; then exit 45; fi
        if nft list table ip rdpi_x >/dev/null 2>&1; then exit 45; fi
    fi
    mkdir -m 0755 "$base"
    useradd --system --user-group --no-create-home --shell /usr/sbin/nologin rdpi
    install -m 0755 proto "$base/proto"
    for part in $roles; do
        install -o rdpi -g rdpi -m 0400 "$part.key" "$base/$part.key"
    done

    if [ "$role" != r ]; then
        install -m 0600 exit.nft "$base/exit.nft"
        printf '%s\n' "$peer" > "$base/entry"
        cat > "$base/net-up" <<'NET'
#!/bin/sh
set -eu
cd /opt/rdpi
wan=$(ip -4 route show default | awk '{for(i=1;i<NF;i++) if($i=="dev"){print $(i+1);exit}}')
case "$wan" in ''|*[!a-zA-Z0-9_.:-]*) exit 1 ;; esac
if ! ip link show dev rdpi0 >/dev/null 2>&1; then
    ip tuntap add dev rdpi0 mode tun user rdpi
fi
if ! ip link show dev rdpi1 >/dev/null 2>&1; then
    ip tuntap add dev rdpi1 mode tun user rdpi
fi
[ "$(cat /sys/class/net/rdpi0/owner)" = "$(id -u rdpi)" ]
[ "$(cat /sys/class/net/rdpi1/owner)" = "$(id -u rdpi)" ]
if ! ip -4 addr show dev rdpi0 | grep -q 'inet 10\.77\.0\.1/30 '; then
    ip addr add 10.77.0.1/30 dev rdpi0
fi
if ! ip -4 addr show dev rdpi1 | grep -q 'inet 10\.77\.1\.1/30 '; then
    ip addr add 10.77.1.1/30 dev rdpi1
fi
ip link set dev rdpi0 mtu 1280 up
ip link set dev rdpi1 mtu 1280 up
if ! nft list table ip rdpi_x >/dev/null 2>&1; then
    {
        sed -e "s/^define WAN = .*/define WAN = \"$wan\"/" \
            -e 's/^define TUN = .*/define TUN = "rdpi0"/' \
            -e 's/^table ip proto_x /table ip rdpi_x /' exit.nft
        printf 'add rule ip rdpi_x input udp dport 41002 ip saddr != %s drop\n' "$(cat entry)"
        printf 'add rule ip rdpi_x input tcp dport 41002 ip saddr != %s drop\n' "$(cat entry)"
        # The TCP exit lives on rdpi1 with its own /30: one tun cannot be
        # attached by two processes, so each transport gets an interface.
        printf 'add rule ip rdpi_x input iifname rdpi1 drop\n'
        printf 'add rule ip rdpi_x forward iifname rdpi1 oifname "%s" ip saddr 10.77.1.2 ct state { new, established, related } accept\n' "$wan"
        printf 'add rule ip rdpi_x forward iifname "%s" oifname rdpi1 ip daddr 10.77.1.2 ct state { established, related } accept\n' "$wan"
        printf 'add rule ip rdpi_x postrouting iifname rdpi1 oifname "%s" ip saddr 10.77.1.2 masquerade\n' "$wan"
    } | nft -f -
fi
sysctl -qw net.ipv4.ip_forward=1
# Docker hosts often run the ip filter FORWARD chain with policy drop. A drop
# there is terminal for the hook, so the rdpi_x accepts cannot help: the
# client traffic must be accepted inside that chain itself.
if nft list chain ip filter FORWARD 2>/dev/null | grep -q 'policy drop'; then
    if ! nft list chain ip filter FORWARD 2>/dev/null | grep -q 'iifname "rdpi0"'; then
        nft insert rule ip filter FORWARD iifname rdpi0 oifname "$wan" ip saddr 10.77.0.2 ct state '{ new, established, related }' accept
        nft insert rule ip filter FORWARD iifname "$wan" oifname rdpi0 ip daddr 10.77.0.2 ct state '{ established, related }' accept
    fi
    if ! nft list chain ip filter FORWARD 2>/dev/null | grep -q 'iifname "rdpi1"'; then
        nft insert rule ip filter FORWARD iifname rdpi1 oifname "$wan" ip saddr 10.77.1.2 ct state '{ new, established, related }' accept
        nft insert rule ip filter FORWARD iifname "$wan" oifname rdpi1 ip daddr 10.77.1.2 ct state '{ established, related }' accept
    fi
fi
NET
        cat > "$units/rdpi-net.service" <<'UNIT'
[Unit]
Description=R-DPI IPv4 forwarding
After=network-online.target nftables.service
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/bin/sh /opt/rdpi/net-up
RemainAfterExit=yes
UNIT
        chmod 0644 "$units/rdpi-net.service"
    fi
    maskargs=""
    if [ "$mask" != "" ]; then
        maskargs=" --tls $cover"
        if [ "$mask" = probe ]; then
            maskargs="$maskargs --cover $cover:443"
        fi
    fi
    for part in $roles; do
        depends=""
        if [ "$part" = x ]; then
            bind=0.0.0.0
            if [ "$role" = both ]; then bind=127.0.0.1; fi
            args="$bind:41002 rdpi0 10.77.0.2 --dns 1.1.1.1:53"
            tcpargs="$bind:41002 rdpi1 10.77.1.2"
            depends="Requires=rdpi-net.service
After=rdpi-net.service"
        else
            args="0.0.0.0:41001 $peer:41002"
            tcpargs=$args
        fi
        cat > "$units/rdpi-$part.service" <<UNIT
[Unit]
Description=R-DPI node $part
After=network-online.target
Wants=network-online.target
$depends

[Service]
User=rdpi
Group=rdpi
ExecStart=$base/proto $part $base/$part.key $args
Restart=on-failure
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
LimitCORE=0

[Install]
WantedBy=multi-user.target
UNIT
        chmod 0644 "$units/rdpi-$part.service"
        # The TCP transport shares the port number with UDP; they never conflict.
        cat > "$units/rdpi-$part-tcp.service" <<UNIT
[Unit]
Description=R-DPI node $part (tcp)
After=network-online.target
Wants=network-online.target
$depends

[Service]
User=rdpi
Group=rdpi
ExecStart=$base/proto $part $base/$part.key $tcpargs --tcp$maskargs
Restart=on-failure
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
LimitCORE=0

[Install]
WantedBy=multi-user.target
UNIT
        chmod 0644 "$units/rdpi-$part-tcp.service"
    done
    printf '%s %s\n' "$role" "$peer" > "$base/deployment"
fi

# Upgrade a matching deployment atomically. No key, firewall or unit
# regeneration on retry. Only restart the services owned by this profile.
systemctl daemon-reload
if [ "$fresh" = no ] && ! cmp -s proto "$base/proto"; then
    [ -s proto ] && [ -f "$base/proto" ] || exit 44
    services=""
    for part in $roles; do
        services="$services rdpi-$part.service"
        if [ -f "$units/rdpi-$part-tcp.service" ]; then
            services="$services rdpi-$part-tcp.service"
        fi
    done
    install -m 0755 proto "$base/proto.new"
    cp -p "$base/proto" "$base/proto.previous.tmp"
    mv -f "$base/proto.previous.tmp" "$base/proto.previous"
    mv -f "$base/proto.new" "$base/proto"
    healthy=yes
    systemctl restart $services || healthy=no
    sleep 2
    for service in $services; do
        systemctl is-active --quiet "$service" || healthy=no
    done
    if [ "$healthy" = no ]; then
        mv -f "$base/proto.previous" "$base/proto"
        systemctl restart $services || true
        exit 47
    fi
fi
for part in $roles; do
    systemctl enable --now "rdpi-$part.service" || exit 47
    # Deployments made before the TCP transport lack the twin services and
    # the binary for them; their UDP-only installation must still succeed.
    if [ -f "$units/rdpi-$part-tcp.service" ]; then
        systemctl enable --now "rdpi-$part-tcp.service" || exit 47
    fi
done
sleep 1
for part in $roles; do
    systemctl is-active --quiet "rdpi-$part.service" || exit 47
    if [ -f "$units/rdpi-$part-tcp.service" ]; then
        systemctl is-active --quiet "rdpi-$part-tcp.service" || exit 47
    fi
done
