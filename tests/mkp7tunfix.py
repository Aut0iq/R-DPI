t = open('/mnt/f/Proto/src/tun.rs').read()

old = '''    inside == client
        && !outside.is_private()
        && !outside.is_loopback()
        && !outside.is_link_local()
        && !matches!(
            outside.octets(),
            [0, ..] | [100, 64..=127, ..] | [224..=255, ..]
        )
}'''
new = '''    // The tunnel inside address of X is the one private destination that is
    // valid by design: the protocol puts its DNS/TCP service there.
    let service = outside.octets() == crate::dns::X_INSIDE;
    inside == client
        && (service
            || (!outside.is_private()
                && !outside.is_loopback()
                && !outside.is_link_local()
                && !matches!(
                    outside.octets(),
                    [0, ..] | [100, 64..=127, ..] | [224..=255, ..]
                )))
}'''
assert old in t, 'allowed anchor'
t = t.replace(old, new)
open('/mnt/f/Proto/src/tun.rs', 'w', newline='\n').write(t)
print('tun exemption ok')
