#!/bin/sh
# temp forward+nat rules for test cascade 10.77.9.x on FI (rdpi9)
ssh -o StrictHostKeyChecking=no -i /root/.ssh/vpn-fi root@2.26.142.242 '
  nft list table ip rdpi_x 2>/dev/null | grep -E "chain|masquerade" | head -6
  echo ---
  nft list table ip rdpi_x 2>/dev/null | grep -q "10.77.9" && { echo already; exit 0; }
  nft add rule ip rdpi_x forward iifname "rdpi9" oifname "ens18" ip saddr 10.77.9.2 ct state { established, related, new } accept 2>&1
  nft add rule ip rdpi_x forward iifname "ens18" oifname "rdpi9" ip daddr 10.77.9.2 ct state { established, related } accept 2>&1
  nft add rule ip rdpi_x postrouting oifname "ens18" ip saddr 10.77.9.0/30 masquerade 2>&1
  echo rc=$?
' </dev/null
