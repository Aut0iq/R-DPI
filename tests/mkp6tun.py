t = open('/mnt/f/Proto/src/tun.rs').read()

# 1. imports
old = 'use std::net::Ipv4Addr;'
new = 'use std::net::{Ipv4Addr, Ipv6Addr};'
assert old in t
t = t.replace(old, new, 1)

# 2. struct + derivation helper + constructor
old = '''pub struct Tun {
    file: File,
    client: Ipv4Addr,
}'''
new = '''pub struct Tun {
    file: File,
    client: Ipv4Addr,
    client6: Ipv6Addr,
}

// The tunnel IPv6 derives from the client IPv4, so both endpoints compute the
// same address without new configuration: fd77:9::<v4 as two hex groups>.
pub fn tunnel_v6(client: Ipv4Addr) -> Ipv6Addr {
    let bits = u32::from(client);
    Ipv6Addr::new(0xfd77, 0x0009, 0, 0, 0, 0, (bits >> 16) as u16, bits as u16)
}'''
assert old in t
t = t.replace(old, new)

old = '''        if !client.is_private() {
            return Err(io::Error::other("expected a private client IPv4"));
        }
        Ok(Self { file, client })'''
new = '''        if !client.is_private() {
            return Err(io::Error::other("expected a private client IPv4"));
        }
        Ok(Self {
            file,
            client,
            client6: tunnel_v6(client),
        })'''
assert old in t
t = t.replace(old, new)

# 3. validation call sites gain client6
t = t.replace(
    'Ok(n) if allowed(&packet[..n], self.client, from_client) => {',
    'Ok(n) if allowed(&packet[..n], self.client, self.client6, from_client) => {',
)
t = t.replace(
    'if !allowed(packet, self.client, from_client) {',
    'if !allowed(packet, self.client, self.client6, from_client) {',
)

# 4. fragmentation_needed branches on version
old = '''pub fn fragmentation_needed(dropped: &[u8], mtu: usize) -> Option<Vec<u8>> {
    if dropped.len() < 28 || dropped[0] != 0x45 || !(576..=MTU).contains(&mtu) {
        return None;
    }'''
new = '''pub fn fragmentation_needed(dropped: &[u8], mtu: usize) -> Option<Vec<u8>> {
    if !dropped.is_empty() && dropped[0] >> 4 == 6 {
        return fragmentation_needed6(dropped, mtu);
    }
    if dropped.len() < 28 || dropped[0] != 0x45 || !(576..=MTU).contains(&mtu) {
        return None;
    }'''
assert old in t
t = t.replace(old, new)

# 5. v6 helpers inserted before allowed()
old = '''fn allowed(packet: &[u8], client: Ipv4Addr, from_client: bool) -> bool {
    if !(20..=MTU).contains(&packet.len())'''
new = '''fn checksum_parts(a: &[u8], b: &[u8]) -> u16 {
    let mut sum = 0u32;
    for data in [a, b] {
        let mut i = 0;
        while i + 1 < data.len() {
            sum += u16::from_be_bytes([data[i], data[i + 1]]) as u32;
            i += 2;
        }
        if i < data.len() {
            sum += (data[i] as u32) << 8;
        }
    }
    while sum >> 16 != 0 {
        sum = (sum & 0xffff) + (sum >> 16);
    }
    !(sum as u16)
}

// RFC 4443 Packet Too Big. The checksum covers the IPv6 pseudo-header, which
// is why the ICMPv6 checksum cannot be computed over the message alone.
fn fragmentation_needed6(dropped: &[u8], mtu: usize) -> Option<Vec<u8>> {
    if dropped.len() < 48 || dropped[0] >> 4 != 6 || !(576..=MTU).contains(&mtu) {
        return None;
    }
    let quote_len = dropped.len().min(1280 - 40 - 8);
    let mut out = vec![0u8; 40 + 8 + quote_len];
    out[0] = 0x60;
    out[4..6].copy_from_slice(&((8 + quote_len) as u16).to_be_bytes());
    out[6] = 58;
    out[7] = 64;
    out[8..24].copy_from_slice(&dropped[24..40]);
    out[24..40].copy_from_slice(&dropped[8..24]);
    out[40] = 2;
    out[44..48].copy_from_slice(&(mtu as u32).to_be_bytes());
    out[48..].copy_from_slice(&dropped[..quote_len]);
    let mut pseudo = Vec::with_capacity(40);
    pseudo.extend_from_slice(&out[8..40]);
    pseudo.extend_from_slice(&((8 + quote_len) as u32).to_be_bytes());
    pseudo.extend_from_slice(&[0, 0, 0, 58]);
    let sum = checksum_parts(&pseudo, &out[40..]);
    out[42..44].copy_from_slice(&sum.to_be_bytes());
    Some(out)
}

fn chain_has_no_fragment(packet: &[u8]) -> bool {
    let mut next = packet[6];
    let mut offset = 40usize;
    loop {
        match next {
            0 | 43 | 60 => {
                if offset + 2 > packet.len() {
                    return false;
                }
                let len = (packet[offset + 1] as usize + 1) * 8;
                if offset + len > packet.len() {
                    return false;
                }
                next = packet[offset];
                offset += len;
            }
            44 => return false,
            _ => return true,
        }
    }
}

fn public6(addr: Ipv6Addr) -> bool {
    let seg = addr.segments();
    addr != Ipv6Addr::UNSPECIFIED
        && addr != Ipv6Addr::LOOPBACK
        && seg[0] & 0xff00 != 0xff00 // not multicast
        && seg[0] & 0xffc0 != 0xfe80 // not link-local
        && seg[0] & 0xfe00 != 0xfc00 // not ULA, reserved for tunnel internals
        && !(seg[0] == 0 && seg[1] == 0 && seg[2] == 0 && seg[3] == 0 && seg[4] == 0xffff)
}

fn allowed(packet: &[u8], client: Ipv4Addr, client6: Ipv6Addr, from_client: bool) -> bool {
    if !packet.is_empty() && packet[0] >> 4 == 6 {
        if !(40..=MTU).contains(&packet.len())
            || usize::from(u16::from_be_bytes([packet[4], packet[5]])) + 40 != packet.len()
        {
            return false;
        }
        let src = Ipv6Addr::from(<[u8; 16]>::try_from(&packet[8..24]).unwrap());
        let dst = Ipv6Addr::from(<[u8; 16]>::try_from(&packet[24..40]).unwrap());
        let (inside, outside) = if from_client { (src, dst) } else { (dst, src) };
        return inside == client6 && public6(outside) && chain_has_no_fragment(packet);
    }
    if !(20..=MTU).contains(&packet.len())'''
assert old in t
t = t.replace(old, new)

open('/mnt/f/Proto/src/tun.rs', 'w', newline='\n').write(t)
print('tun patched')
