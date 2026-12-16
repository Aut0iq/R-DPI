#!/bin/sh
for s in rdpi-net rdpi-r rdpi-x rdpi-r-tcp rdpi-x-tcp; do
    printf '%s: %s\n' "$s" "$(systemctl is-active "$s.service")"
done
echo "nft-rdpi1-rules: $(nft list table ip rdpi_x 2>/dev/null | grep -c rdpi1)"
ip -4 addr show rdpi1 2>/dev/null | grep inet || echo rdpi1-no-addr
