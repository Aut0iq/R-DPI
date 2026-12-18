# unit test: ctrl command round trip through the reliable transport
t = open('/mnt/f/Proto/src/transport.rs').read()
marker = '#[cfg(test)]\nmod tests {'
assert marker in t

add = '''
    #[test]
    fn ctrl_commands_roundtrip_reliably_in_order_of_arrival() {
        let (left, right) = test_endpoints();
        let mut c = Transport::new(left, true, true);
        let mut x = Transport::new(right, false, true);
        let start = std::time::Instant::now();
        // drive the handshake: READY then its ack
        let hello = c.tick(start).unwrap();
        assert!(x.receive(&hello, start, |_| unreachable!()).unwrap());
        let ack = x.tick(start).unwrap();
        assert!(c.receive(&ack, start, |_| unreachable!()).unwrap());
        assert!(c.ready && x.ready);
        let now = start + std::time::Duration::from_millis(5);
        let frame = c.ctrl(&[2, 0, 7, 1, 2, 3], now).unwrap();
        assert!(x.receive(&frame, now, |_| unreachable!()).unwrap());
        let got = x.ctrl_inbox.pop_front().unwrap();
        assert_eq!(got, vec![2, 0, 7, 1, 2, 3]);
        // duplicate delivery of the same reliable id is not surfaced twice
        assert!(x.receive(&frame, now, |_| unreachable!()).is_ok());
        assert!(x.ctrl_inbox.is_empty());
    }
'''
idx = t.index(marker) + len(marker)
t = t[:idx] + add + t[idx:]
open('/mnt/f/Proto/src/transport.rs', 'w', newline='\n').write(t)
print('transport test added')
