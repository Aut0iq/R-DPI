#!/bin/bash
nft -f - <<'EOF'
table ip rdpi_c {}
delete table ip rdpi_c
table ip rdpi_c {
  map alias_real { type ipv4_addr : ipv4_addr; }
  map alias_act { type ipv4_addr : mark; }
  chain classify {
    type filter hook output priority mangle; policy accept;
    meta mark set ct mark
    ct mark != 0 return
    meta l4proto { udp, tcp } th dport { 53, 853 } ip daddr != { 127.0.0.0/8, 10.77.0.1 } reject
    meta mark set ip daddr map @alias_act
    meta mark != 0 ct mark set meta mark return
    ip daddr 10.77.0.1 meta mark set 0x71 ct mark set 0x71 return
    ip daddr 203.0.113.0/24 meta mark set 0x72 ct mark set 0x72 return
    meta mark set 0x71 ct mark set 0x71
  }
  chain natout {
    type nat hook output priority dstnat; policy accept;
    dnat ip to ip daddr map @alias_real
  }
}
EOF
echo "nft_status=$?"
nft add element ip rdpi_c alias_real '{ 100.127.0.1 : 203.0.113.7 }'
echo "add_real=$?"
nft add element ip rdpi_c alias_act '{ 100.127.0.1 : 0x72 }'
echo "add_act=$?"
nft list table ip rdpi_c 2>&1 | head -4
echo "inner done"
