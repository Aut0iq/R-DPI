#!/bin/sh
# One-time additive fix on a live X server: allow rdpi0 forwarding inside the
# iptables/nft filter FORWARD chain whose policy is DROP. Matches only rdpi0
# traffic, so existing docker/service rules are untouched.
set -eu
WAN=$(ip route show default | awk '{print $5; exit}')
echo "wan=$WAN"
nft insert rule ip filter FORWARD iifname rdpi0 oifname "$WAN" ip saddr 10.77.0.2 ct state '{ new, established, related }' accept
nft insert rule ip filter FORWARD iifname "$WAN" oifname rdpi0 ip daddr 10.77.0.2 ct state '{ established, related }' accept
echo inserted
iptables -L FORWARD -n -v | head -5
