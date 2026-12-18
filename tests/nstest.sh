#!/bin/sh
mount -t tmpfs -o mode=0755 tmpfs /run || echo mount-fail
mkdir /run/netns 2>/dev/null
ip netns add c || echo netns-add-fail
ip link add c0 type veth peer name r0 || echo veth-fail
ip netns exec c echo netns-exec-works
echo ALL-OK