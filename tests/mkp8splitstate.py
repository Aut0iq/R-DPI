# 1) AliasPool: sweep public + expiry reporting
t = open('/mnt/f/Proto/src/dns.rs').read()
old = '''    fn sweep(&mut self, now: Instant) {
        let dead: Vec<u32> = self
            .bindings
            .iter()
            .filter(|(_, b)| b.expires <= now)
            .map(|(a, _)| *a)
            .collect();
        for alias in dead {
            self.bindings.remove(&alias);
            self.free.push(alias - self.base);
        }
    }'''
new = '''    // Expire dead bindings, returning their alias addresses so the daemon
    // can drop the matching nftables map elements.
    pub fn sweep(&mut self, now: Instant) -> Vec<Ipv4Addr> {
        let dead: Vec<u32> = self
            .bindings
            .iter()
            .filter(|(_, b)| b.expires <= now)
            .map(|(a, _)| *a)
            .collect();
        for alias in &dead {
            self.bindings.remove(alias);
            self.free.push(alias - self.base);
        }
        dead.into_iter().map(Ipv4Addr::from).collect()
    }'''
assert old in t, 'sweep'
t = t.replace(old, new)

# alloc uses the new sweep signature
old = '''        self.sweep(now);
        let index = if let Some(reused) = self.free.pop() {'''
new = '''        let _ = self.sweep(now);
        let index = if let Some(reused) = self.free.pop() {'''
assert old in t, 'alloc sweep call'
t = t.replace(old, new)
open('/mnt/f/Proto/src/dns.rs', 'w', newline='\n').write(t)

# 2) policy.rs: expose manual rows + geo rows for the nft renderer
p = open('/mnt/f/Proto/src/policy.rs').read()
old = '''pub struct Snapshot {
    prefixes: PrefixTable,
    domains: DomainTree,
    geo_rows: Vec<(u8, u32, [u8; 2])>,
    geo_enabled: bool,
    pub default_action: Action,
}'''
new = '''pub struct Snapshot {
    pub(crate) prefixes: PrefixTable,
    domains: DomainTree,
    pub(crate) geo_rows: Vec<(u8, u32, [u8; 2])>,
    pub(crate) geo_enabled: bool,
    pub default_action: Action,
}'''
assert old in p, 'snapshot'
p = p.replace(old, new)
old = '''struct PrefixTable(Vec<(u8, u32, Action)>);'''
new = '''pub(crate) struct PrefixTable(pub(crate) Vec<(u8, u32, Action)>);'''
assert old in p
p = p.replace(old, new)
# mask helper used by the renderer — actually unused; skip
p = p.replace('''// Parse policy lines''', '''impl Snapshot {
    // Manual prefix rows sorted longest-first for the nft renderer.
    pub fn manual_sorted(&self) -> Vec<(u8, u32, Action)> {
        let mut rows = self.prefixes.0.clone();
        rows.sort_by(|a, b| b.0.cmp(&a.0));
        rows
    }

    // Geo rows split by action: RU goes direct, other known countries tunnel.
    pub fn geo_split(&self) -> (Vec<String>, Vec<String>) {
        let mut ru = Vec::new();
        let mut other = Vec::new();
        for &(len, net, cc) in &self.geo_rows {
            let cidr = format!("{}/{}", Ipv4Addr::from(net), len);
            if &cc == b"RU" {
                ru.push(cidr);
            } else {
                other.push(cidr);
            }
        }
        (ru, other)
    }
}

// Parse policy lines''')
open('/mnt/f/Proto/src/policy.rs', 'w', newline='\n').write(p)

# 3) nftsplit: drop the unused mask_of hack remnants — remove the mask_len reference if any
n = open('/mnt/f/Proto/src/nftsplit.rs').read()
n = n.replace('''        let mark = mark_of(*action);
        let mask = crate::policy::mask_len(*len);
        let _ = mask;
''', '''        let mark = mark_of(*action);
''') if 'mask_len' in n else n
open('/mnt/f/Proto/src/nftsplit.rs', 'w', newline='\n').write(n)
print('stage ok')
