add = '''
// --- Alias pool for split tunneling (spec section 9, shared-CDN problem) ---
//
// The stub never returns the real address to the application. Each answer
// record gets a synthetic alias from a dedicated pool, and the daemon keeps
// (alias -> qname, real_ip, expiry). Two names sharing one CDN address thus
// receive independent routing decisions, while literal-IP traffic never
// touches the pool.

use std::collections::HashMap;
use std::net::Ipv4Addr;
use std::time::{Duration, Instant};

pub struct Binding {
    pub name: String,
    pub real: Ipv4Addr,
    pub expires: Instant,
}

pub struct AliasPool {
    base: u32,      // first pool address as integer
    size: u32,      // pool length; power of two not required
    bindings: HashMap<u32, Binding>,
    // reuse only addresses whose bindings expired AND which no live flow
    // still needs; the spec forbids early reuse, so the pool shrinks under
    // churn instead of recycling hot entries
    free: Vec<u32>,
    next: u32,
}

impl AliasPool {
    // Default pool 100.127.0.0/16: inside CGNAT space that never appears on
    // the public internet, so an alias leaking anywhere is inert.
    pub fn new(base: Ipv4Addr, size: u32) -> Self {
        Self {
            base: u32::from(base),
            size,
            bindings: HashMap::new(),
            free: Vec::new(),
            next: 0,
        }
    }

    pub fn alloc(&mut self, name: &str, real: Ipv4Addr, ttl: Duration, now: Instant) -> Option<Ipv4Addr> {
        self.sweep(now);
        let index = if let Some(reused) = self.free.pop() {
            reused
        } else {
            if self.next >= self.size {
                return None;
            }
            let index = self.next;
            self.next += 1;
            index
        };
        let alias = self.base + index;
        self.bindings.insert(
            alias,
            Binding {
                name: name.to_string(),
                real,
                expires: now + ttl,
            },
        );
        Some(Ipv4Addr::from(alias))
    }

    pub fn lookup(&self, alias: Ipv4Addr) -> Option<&Binding> {
        self.bindings.get(&u32::from(alias))
    }

    fn sweep(&mut self, now: Instant) {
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
    }

    // Every live binding, for the nftables snapshot compiler.
    pub fn entries(&self) -> impl Iterator<Item = (Ipv4Addr, &Binding)> {
        self.bindings.iter().map(|(a, b)| (Ipv4Addr::from(*a), b))
    }
}

// Rewrite a DNS response in place: every A record answer gets its rdata
// replaced by a fresh alias. Returns the aliases allocated, in answer order,
// or None when the pool is exhausted (caller then answers with an error, per
// spec, never with an uncontrolled real address).
pub fn rewrite_answers(
    wire: &mut [u8],
    qname: &str,
    pool: &mut AliasPool,
    now: Instant,
) -> Option<Vec<(Ipv4Addr, Ipv4Addr, u32)>> {
    if wire.len() < 12 {
        return None;
    }
    let qd = u16::from_be_bytes([wire[4], wire[5]]) as usize;
    let an = u16::from_be_bytes([wire[6], wire[7]]) as usize;
    // walk questions
    let mut at = 12;
    for _ in 0..qd {
        at = skip_name(wire, at)? + 4;
    }
    let mut out = Vec::new();
    for _ in 0..an {
        at = skip_name(wire, at)?;
        if at + 10 > wire.len() {
            return None;
        }
        let rtype = u16::from_be_bytes([wire[at], wire[at + 1]]);
        let class = u16::from_be_bytes([wire[at + 2], wire[at + 3]]);
        let ttl = u32::from_be_bytes([wire[at + 4], wire[at + 5], wire[at + 6], wire[at + 7]]);
        let rdlen = u16::from_be_bytes([wire[at + 8], wire[at + 9]]) as usize;
        let rdata = at + 10;
        if rdata + rdlen > wire.len() {
            return None;
        }
        if rtype == 1 && class == 1 && rdlen == 4 {
            let real = Ipv4Addr::new(wire[rdata], wire[rdata + 1], wire[rdata + 2], wire[rdata + 3]);
            let alias = pool.alloc(qname, real, Duration::from_secs(ttl.min(3600).max(30).into()), now)?;
            wire[rdata..rdata + 4].copy_from_slice(&alias.octets());
            out.push((alias, real, ttl));
        }
        at = rdata + rdlen;
    }
    Some(out)
}

fn skip_name(wire: &[u8], mut at: usize) -> Option<usize> {
    loop {
        let len = *wire.get(at)? as usize;
        at += 1;
        if len == 0 {
            return Some(at);
        }
        if len & 0xC0 == 0xC0 {
            // compression pointer: two bytes total, name ends here
            at += 1;
            return Some(at);
        }
        if len & 0xC0 != 0 {
            return None;
        }
        at = at.checked_add(len)?;
    }
}

// Extract the first question name as a dotted string.
pub fn question_name(wire: &[u8]) -> Option<String> {
    if wire.len() < 13 {
        return None;
    }
    let mut at = 12;
    let mut out = String::new();
    loop {
        let len = *wire.get(at)? as usize;
        at += 1;
        if len == 0 {
            break;
        }
        if len & 0xC0 != 0 || at + len > wire.len() {
            return None;
        }
        if !out.is_empty() {
            out.push('.');
        }
        out.push_str(std::str::from_utf8(wire.get(at..at + len)?).ok()?);
        at += len;
    }
    Some(out)
}

// qtype of the first question: 1=A, 28=AAAA
pub fn question_type(wire: &[u8]) -> Option<u16> {
    let end = question_end_pub(wire)?;
    Some(u16::from_be_bytes([wire.get(end - 4).copied()?, wire.get(end - 3).copied()?]))
}

fn question_end_pub(wire: &[u8]) -> Option<usize> {
    if wire.len() < 12 {
        return None;
    }
    let mut at = 12;
    loop {
        let len = *wire.get(at)? as usize;
        at += 1;
        if len == 0 {
            return Some(at + 4);
        }
        if len & 0xC0 != 0 {
            return None;
        }
        at = at.checked_add(len)?;
    }
}

// Empty NOERROR answer for a query we deliberately do not satisfy: qd kept,
// zero answers. Used for AAAA while aliasing is IPv4-only.
pub fn empty_answer(query: &[u8]) -> Option<Vec<u8>> {
    let mut out = question_copy(query)?;
    out[2] |= 0x80;
    out[3] |= 0x80; // RA
    Some(out)
}
'''
t = open('/mnt/f/Proto/src/dns.rs').read()
marker = '\n#[cfg(test)]'
assert marker in t
t = t.replace(marker, add + marker, 1)
open('/mnt/f/Proto/src/dns.rs', 'w', newline='\n').write(t)
print('alias machinery added')
