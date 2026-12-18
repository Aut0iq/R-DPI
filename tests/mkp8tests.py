add = '''
    fn pool() -> super::AliasPool {
        super::AliasPool::new(std::net::Ipv4Addr::new(100, 127, 0, 0), 4)
    }

    #[test]
    fn aliases_are_allocated_rewritten_and_expire() {
        use super::*;
        let now = std::time::Instant::now();
        let mut pool = pool();
        // response: header + question www.example.com + one A answer 203.0.113.7
        let mut wire = vec![
            0x12, 0x34, 0x81, 0x80, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00,
        ];
        for label in [&b"www"[..], b"example", b"com"] {
            wire.push(label.len() as u8);
            wire.extend_from_slice(label);
        }
        wire.extend_from_slice(&[0, 0, 1, 0, 1]);
        let qend = wire.len();
        wire.extend_from_slice(&[0xc0, 0x0c, 0, 1, 0, 1, 0, 0, 0, 60, 0, 4, 203, 0, 113, 7]);
        let pairs = rewrite_answers(&mut wire, "www.example.com", &mut pool, now).unwrap();
        assert_eq!(pairs.len(), 1);
        let (alias, real, _ttl) = pairs[0];
        assert_eq!(real, std::net::Ipv4Addr::new(203, 0, 113, 7));
        assert_eq!(&wire[qend + 12..], alias.octets());
        assert_eq!(pool.lookup(alias).unwrap().real, real);
        assert_eq!(pool.lookup(alias).unwrap().name, "www.example.com");
        // expiry frees the slot for reuse
        let later = now + std::time::Duration::from_secs(120);
        let dead = pool.sweep(later);
        assert_eq!(dead, vec![alias]);
        assert!(pool.lookup(alias).is_none());
    }

    #[test]
    fn pool_exhaustion_reports_none() {
        use super::*;
        let now = std::time::Instant::now();
        let mut pool = pool(); // size 4, indices 1..=3 usable
        let mut wire = vec![
            0, 0, 0x81, 0x80, 0, 1, 0, 1, 0, 0, 0, 0, 1, b'a', 0, 0, 1, 0, 1,
        ];
        let qend = wire.len();
        wire.extend_from_slice(&[0xc0, 0x0c, 0, 1, 0, 1, 0, 0, 0, 60, 0, 4, 1, 2, 3, 4]);
        for _ in 0..3 {
            assert!(pool.alloc("x", "1.2.3.4".parse().unwrap(), std::time::Duration::from_secs(60), now).is_some());
        }
        assert!(pool.alloc("y", "1.2.3.4".parse().unwrap(), std::time::Duration::from_secs(60), now).is_none());
        let _ = (wire, qend);
    }

    #[test]
    fn question_parsing_roundtrip() {
        use super::*;
        let q = query();
        assert_eq!(question_name(&q).unwrap(), "www.example.com");
        assert_eq!(question_type(&q).unwrap(), 1);
    }
'''
t = open('/mnt/f/Proto/src/dns.rs').read()
marker = '''    #[test]
    fn ctrl_roundtrip() {'''
assert marker in t
idx = t.index(marker)
t = t[:idx] + add + '\n' + t[idx:]
open('/mnt/f/Proto/src/dns.rs', 'w', newline='\n').write(t)
print('alias tests added')
