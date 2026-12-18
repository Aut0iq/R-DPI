w = open('/mnt/f/Proto/src/wire.rs').read()

w = w.replace(
    'Channel::new(&root, b"KAT", &[9; 32], init, true, PAD)',
    'Channel::new(&root, b"KAT", &[9; 32], init, true, PAD, 0)',
)
w = w.replace(
    'Channel::new(&root, b"KAT", &[8; 32], init, false, pad)',
    'Channel::new(&root, b"KAT", &[8; 32], init, false, pad, 0)',
)

# jitter unit test appended inside the tests module, before its closing brace
old = '''    #[test]
    fn padding_profiles_and_cross_profile_acceptance() {'''
new = '''    #[test]
    fn jitter_is_bounded_deterministic_per_pn_and_off_at_zero() {
        let root = Hkdf::from_prk(&[4; 32]).unwrap();
        let mut ch = Channel::new(&root, b"KAT", &[7; 32], true, false, 0, 2);
        let first = ch.jitter_ns();
        assert!(first <= 2_000_000);
        // Same packet number, same value.
        assert_eq!(first, ch.jitter_ns());
        // Consume the packet number: values may differ but stay in range.
        ch.seal(Kind::Relay, &[1; 40]).unwrap();
        for _ in 0..200 {
            assert!(ch.jitter_ns() <= 2_000_000);
            ch.seal(Kind::Relay, &[1; 40]).unwrap();
        }
        // Jitter zero means no delay ever.
        let calm = Channel::new(&root, b"KAT", &[7; 32], true, false, 0, 0);
        assert_eq!(calm.jitter_ns(), 0);
    }

    #[test]
    fn padding_profiles_and_cross_profile_acceptance() {'''
assert old in w
w = w.replace(old, new)
open('/mnt/f/Proto/src/wire.rs', 'w', newline='\n').write(w)
print('wire tests patched')
