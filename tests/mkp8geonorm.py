p = open('/mnt/f/Proto/src/policy.rs').read()
old = '''        for &(len, net, cc) in &self.geo_rows {
            let cidr = format!("{}/{}", Ipv4Addr::from(net), len);'''
new = '''        for &(len, net, cc) in &self.geo_rows {
            let mask = if len == 0 { 0 } else { u32::MAX << (32 - len) };
            let cidr = format!("{}/{}", Ipv4Addr::from(net & mask), len);'''
assert old in p
p = p.replace(old, new)
open('/mnt/f/Proto/src/policy.rs', 'w', newline='\n').write(p)

n = open('/mnt/f/Proto/src/lib.rs').read()
if 'pub mod nftsplit;' not in n:
    n = n.replace('pub mod node;', 'pub mod nftsplit;\npub mod node;')
    open('/mnt/f/Proto/src/lib.rs', 'w', newline='\n').write(n)
print('geo normalized + module registered')
