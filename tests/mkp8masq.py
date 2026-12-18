n = open('/mnt/f/Proto/src/nftsplit.rs').read()

old = '''    out.push_str("  chain natout {\\n");
    out.push_str("    type nat hook output priority dstnat; policy accept;\\n");
    out.push_str("    dnat ip to ip daddr map @alias_real\\n");
    out.push_str("  }\\n");
    out.push_str("}\\n");
    out
}'''
new = '''    out.push_str("  chain natout {\\n");
    out.push_str("    type nat hook output priority dstnat; policy accept;\\n");
    out.push_str("    dnat ip to ip daddr map @alias_real\\n");
    out.push_str("  }\\n");
    // Locally originated packets pin their source at connect()-time lookup,
    // when the alias still routes into the tun. After DNAT re-routes a direct
    // flow to the physical interface the tunnel source would be wrong, so
    // exactly those packets get masqueraded back to the egress address.
    out.push_str("  chain srcnat {\\n");
    out.push_str("    type nat hook output priority srcnat; policy accept;\\n");
    out.push_str("    meta mark 0x72 ip saddr 10.77.0.2 masquerade\\n");
    out.push_str("  }\\n");
    out.push_str("}\\n");
    out
}'''
assert old in n, 'natout anchor'
n = n.replace(old, new)
open('/mnt/f/Proto/src/nftsplit.rs', 'w', newline='\n').write(n)

# pool: skip index 0, network-address-looking aliases confuse source selection
t = open('/mnt/f/Proto/src/dns.rs').read()
old = '''            bindings: HashMap::new(),
            free: Vec::new(),
            next: 0,'''
new = '''            bindings: HashMap::new(),
            free: Vec::new(),
            next: 1, // .0 looks like a network address to some kernel paths'''
assert old in t, 'pool base'
t = t.replace(old, new)
open('/mnt/f/Proto/src/dns.rs', 'w', newline='\n').write(t)
print('masq+pool ok')
