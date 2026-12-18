t = open('/mnt/f/Proto/src/tun.rs').read()

# fix existing test call sites: add client6 argument
t = t.replace(
    'assert!(allowed(&ptb, client, false));',
    'assert!(allowed(&ptb, client, tunnel_v6(client), false));',
)
t = t.replace(
    '''        assert!(allowed(&p, client, true));
        assert!(!allowed(&p, client, false));
        p[6] = 0x20;
        assert!(!allowed(&p, client, true));
        p[6] = 0;
        p[15] = 3;
        assert!(!allowed(&p, client, true));
        p[15] = 2;
        p[16..20].copy_from_slice(&[169, 254, 169, 254]);
        assert!(!allowed(&p, client, true));''',
    '''        let client6 = tunnel_v6(client);
        assert!(allowed(&p, client, client6, true));
        assert!(!allowed(&p, client, client6, false));
        p[6] = 0x20;
        assert!(!allowed(&p, client, client6, true));
        p[6] = 0;
        p[15] = 3;
        assert!(!allowed(&p, client, client6, true));
        p[15] = 2;
        p[16..20].copy_from_slice(&[169, 254, 169, 254]);
        assert!(!allowed(&p, client, client6, true));''',
)

# v6 tests before the final closing brace of the test module
old_tail = '''        p[16..20].copy_from_slice(&[169, 254, 169, 254]);
        assert!(!allowed(&p, client, client6, true));
    }
}'''
new_tail = '''        p[16..20].copy_from_slice(&[169, 254, 169, 254]);
        assert!(!allowed(&p, client, client6, true));
    }

    fn v6packet(client: Ipv6Addr, outside: Ipv6Addr, payload: usize) -> Vec<u8> {
        let mut p = vec![0u8; 40 + payload];
        p[0] = 0x60;
        p[4..6].copy_from_slice(&(payload as u16).to_be_bytes());
        p[6] = 6;
        p[7] = 64;
        p[8..24].copy_from_slice(&client.octets());
        p[24..40].copy_from_slice(&outside.octets());
        p
    }

    #[test]
    fn ipv6_validation_accepts_public_and_refuses_internal_multicast_fragments() {
        let client4 = Ipv4Addr::new(10, 77, 0, 2);
        let client6 = tunnel_v6(client4);
        let outside: Ipv6Addr = "2001:db8:1::2".parse().unwrap();
        // 10.77.0.2 -> fd77:9::a4d:2
        assert_eq!(client6, "fd77:9::a4d:2".parse().unwrap());
        let p = v6packet(client6, outside, 20);
        assert!(allowed(&p, client4, client6, true));
        assert!(!allowed(&p, client4, client6, false));
        // ULA outside is refused: it belongs to tunnel internals.
        let bad = v6packet(client6, "fd12::1".parse().unwrap(), 20);
        assert!(!allowed(&bad, client4, client6, true));
        // Multicast, link-local and v4-mapped outside are refused.
        for bad in ["ff02::1", "fe80::1", "::ffff:8.8.8.8"] {
            let p = v6packet(client6, bad.parse().unwrap(), 20);
            assert!(!allowed(&p, client4, client6, true), "{bad}");
        }
        // Length mismatch is refused.
        let mut broken = v6packet(client6, outside, 20);
        broken[5] = 21;
        assert!(!allowed(&broken, client4, client6, true));
        // A fragment header anywhere in the chain is refused.
        let mut frag = v6packet(client6, outside, 28);
        frag[6] = 0; // hop-by-hop first
        frag[40] = 44; // then fragment
        frag[41] = 2; // (2+1)*8 = 24 bytes of hop-by-hop options
        assert!(!allowed(&frag, client4, client6, true));
        // Extension chain without fragments passes the chain check.
        let mut clean = v6packet(client6, outside, 28);
        clean[6] = 0;
        clean[40] = 6; // hop-by-hop then straight to TCP
        clean[41] = 2;
        assert!(chain_has_no_fragment(&clean));
    }

    #[test]
    fn fragmentation_needed6_is_valid_and_passes_ingress_validation() {
        let client4 = Ipv4Addr::new(10, 77, 0, 2);
        let client6 = tunnel_v6(client4);
        let outside: Ipv6Addr = "2001:db8:1::2".parse().unwrap();
        let inner = v6packet(client6, outside, 1280);
        let ptb = fragmentation_needed(&inner, 1300).unwrap();
        assert_eq!(ptb[0] >> 4, 6);
        assert_eq!(ptb[6], 58);
        assert_eq!(ptb[40], 2);
        assert_eq!(u32::from_be_bytes([ptb[44], ptb[45], ptb[46], ptb[47]]), 1300);
        // ICMPv6 checksum verifies against the pseudo-header.
        let len = u32::from(u16::from_be_bytes([ptb[4], ptb[5]]));
        let mut pseudo = Vec::new();
        pseudo.extend_from_slice(&ptb[8..40]);
        pseudo.extend_from_slice(&len.to_be_bytes());
        pseudo.extend_from_slice(&[0, 0, 0, 58]);
        assert_eq!(checksum_parts(&pseudo, &ptb[40..]), 0);
        // Passes the same ingress validation as reverse traffic.
        assert!(allowed(&ptb, client4, client6, false));
    }
}'''
assert old_tail in t
t = t.replace(old_tail, new_tail)
open('/mnt/f/Proto/src/tun.rs', 'w', newline='\n').write(t)
print('tun tests patched')
