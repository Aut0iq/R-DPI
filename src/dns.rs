// DNS over CTRL: queries travel inside the encrypted end-to-end channel
// and are resolved at the exit, so the provider of C never observes them.
//
// CTRL command layout (after the reliable id): command byte, then
//   DNS_QUERY    = 2: tag:u16 + query wire bytes        (C -> X)
//   DNS_RESPONSE = 3: tag:u16 + response wire bytes     (X -> C)
// The tag correlates a response with its query; ids inside the DNS wire
// format itself are managed hop by hop and rewritten at each relay point.

pub const DNS_QUERY: u8 = 2;
pub const DNS_RESPONSE: u8 = 3;

// Largest response X will put into one CTRL frame. Bigger answers come
// back with the truncation bit and the stub retries over DNS/TCP through
// the tunnel. Sized so the sealed E-frame stays under the inner ceiling.
pub const CTRL_CAP: usize = 1100;

// Tunnel inside address of X, matching what install.sh assigns to rdpi0.
// The DNS/TCP service listens there; reachable only through the tunnel.
pub const X_INSIDE: [u8; 4] = [10, 77, 0, 1];

fn question_end(wire: &[u8]) -> Option<usize> {
    if wire.len() < 12 {
        return None;
    }
    let mut at = 12;
    loop {
        let len = *wire.get(at)? as usize;
        at += 1;
        if len == 0 {
            return Some(at + 4); // qtype + qclass
        }
        if len & 0xC0 != 0 {
            return None; // compression belongs in answers, not questions
        }
        at = at.checked_add(len)?;
    }
}

// Header plus question only, for truncation and error answers.
fn question_copy(wire: &[u8]) -> Option<Vec<u8>> {
    let end = question_end(wire)?;
    if end > wire.len() {
        return None;
    }
    let mut out = wire[..end].to_vec();
    out[3] &= !0x20; // Synthetic answers do not carry the upstream AD assertion.
    for count in [6, 8, 10] {
        // ancount, nscount, arcount zeroed, qdcount kept
        out[count] = 0;
        out[count + 1] = 0;
    }
    Some(out)
}

// Answer of last resort: the query with QR set and rcode SERVFAIL, no
// answer records. Sent when the tunnel or the resolver cannot answer.
pub fn servfail(query: &[u8]) -> Option<Vec<u8>> {
    let mut out = question_copy(query)?;
    out[2] |= 0x80; // QR: this is a response
    out[3] = (out[3] & 0xF0) | 2; // RCODE 2 = SERVFAIL, RA preserved-ish
    out[3] |= 0x80; // RA: recursion available, matching typical stubs
    Some(out)
}

// Truncated answer: header plus question with TC set, signalling the
// stub to retry over TCP. Spec-compliant minimal truncation.
pub fn truncated(response: &[u8]) -> Option<Vec<u8>> {
    let mut out = question_copy(response)?;
    out[2] |= 0x80 | 0x02; // QR + TC
    Some(out)
}

pub fn is_truncated(response: &[u8]) -> bool {
    response.len() >= 4 && response[2] & 0x02 != 0
}

pub fn id_of(wire: &[u8]) -> Option<u16> {
    Some(u16::from_be_bytes(wire.get(..2)?.try_into().ok()?))
}

pub fn encode(command: u8, tag: u16, wire: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(3 + wire.len());
    out.push(command);
    out.extend_from_slice(&tag.to_be_bytes());
    out.extend_from_slice(wire);
    out
}

pub fn decode(ctrl: &[u8]) -> Option<(u8, u16, &[u8])> {
    let command = *ctrl.first()?;
    let tag = u16::from_be_bytes(ctrl.get(1..3)?.try_into().ok()?);
    Some((command, tag, ctrl.get(3..)?))
}

// DNS/TCP server for truncated answers, bound to the tunnel-facing inside
// address of X. Plain blocking threads: the kernel delivers these connections
// through the tun device, so they need nothing from the daemon event loop.
pub fn tcp_server(bind: std::net::SocketAddr, upstream: std::net::SocketAddr) -> std::io::Result<()> {
    use std::io::{Read, Write};
    let listener = std::net::TcpListener::bind(bind)?;
    for stream in listener.incoming() {
        let Ok(mut stream) = stream else { continue };
        std::thread::spawn(move || {
            let _ = stream.set_read_timeout(Some(std::time::Duration::from_secs(6)));
            loop {
                let mut lenbuf = [0u8; 2];
                if stream.read_exact(&mut lenbuf).is_err() {
                    return;
                }
                let len = u16::from_be_bytes(lenbuf) as usize;
                if len == 0 || len > 8192 {
                    return;
                }
                let mut query = vec![0u8; len];
                if stream.read_exact(&mut query).is_err() {
                    return;
                }
                let response = exchange_tcp(upstream, &query).or_else(|| servfail(&query));
                let Some(response) = response else { return };
                let size = (response.len() as u16).to_be_bytes();
                if stream.write_all(&size).and_then(|_| stream.write_all(&response)).is_err() {
                    return;
                }
            }
        });
    }
    Ok(())
}

// Use TCP on both hops: the upstream UDP response may itself have TC set.
pub fn tcp_query(query: &[u8]) -> Option<Vec<u8>> {
    exchange_tcp(std::net::SocketAddr::from((X_INSIDE, 53)), query)
}

fn exchange_tcp(server: std::net::SocketAddr, query: &[u8]) -> Option<Vec<u8>> {
    use std::io::{Read, Write};
    let id = id_of(query)?;
    let mut stream = std::net::TcpStream::connect_timeout(&server, std::time::Duration::from_secs(4)).ok()?;
    stream.set_read_timeout(Some(std::time::Duration::from_secs(5))).ok()?;
    stream.set_write_timeout(Some(std::time::Duration::from_secs(4))).ok()?;
    stream.write_all(&(query.len() as u16).to_be_bytes()).ok()?;
    stream.write_all(query).ok()?;
    let mut lenbuf = [0u8; 2];
    stream.read_exact(&mut lenbuf).ok()?;
    let len = u16::from_be_bytes(lenbuf) as usize;
    if len == 0 || len > 8192 {
        return None;
    }
    let mut response = vec![0u8; len];
    stream.read_exact(&mut response).ok()?;
    (response.len() >= 12 && response[2] & 0x80 != 0
        && id_of(&response) == Some(id) && !is_truncated(&response)).then_some(response)
}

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
    expiry: std::collections::BinaryHeap<std::cmp::Reverse<(Instant, u32)>>,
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
            expiry: Default::default(),
            next: 1, // .0 looks like a network address to some kernel paths
        }
    }

    pub fn alloc(&mut self, name: &str, real: Ipv4Addr, ttl: Duration, now: Instant) -> Option<Ipv4Addr> {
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
        self.expiry.push(std::cmp::Reverse((now + ttl, alias)));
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

    // Expire dead bindings, returning their alias addresses so the daemon
    // can drop the matching nftables map elements.
    pub fn sweep(&mut self, now: Instant) -> Vec<Ipv4Addr> {
        let mut dead = Vec::new();
        while let Some(&std::cmp::Reverse((expires, alias))) = self.expiry.peek() {
            if expires > now { break; }
            self.expiry.pop();
            self.bindings.remove(&alias);
            self.free.push(alias - self.base);
            dead.push(Ipv4Addr::from(alias));
        }
        dead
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
            let ttl = ttl.clamp(30, 3600);
            let alias = pool.alloc(qname, real, Duration::from_secs(ttl.into()), now)?;
            wire[3] &= !0x20;
            wire[at + 4..at + 8].copy_from_slice(&ttl.to_be_bytes());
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
    let end = question_end(wire)?;
    Some(u16::from_be_bytes([wire.get(end - 4).copied()?, wire.get(end - 3).copied()?]))
}

// Empty NOERROR answer for a query we deliberately do not satisfy: qd kept,
// zero answers. Used for AAAA while aliasing is IPv4-only.
pub fn empty_answer(query: &[u8]) -> Option<Vec<u8>> {
    let mut out = question_copy(query)?;
    out[2] |= 0x80;
    out[3] |= 0x80; // RA
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn query() -> Vec<u8> {
        // id 0x1234, standard query, one question: www.example.com A IN
        let mut q = vec![
            0x12, 0x34, 0x01, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
        ];
        for label in [&b"www"[..], b"example", b"com"] {
            q.push(label.len() as u8);
            q.extend_from_slice(label);
        }
        q.extend_from_slice(&[0, 0, 1, 0, 1]);
        q
    }

    #[test]
    fn servfail_keeps_id_and_question() {
        let q = query();
        let out = servfail(&q).unwrap();
        assert_eq!(&out[..2], &[0x12, 0x34]);
        assert_eq!(out[2] & 0x80, 0x80);
        assert_eq!(out[3] & 0x0F, 2);
        assert_eq!(out.len(), q.len());
        assert_eq!(&out[12..], &q[12..]);
    }

    #[test]
    fn truncation_sets_tc_and_drops_answers() {
        let mut r = query();
        r[2] = 0x81;
        r[3] = 0x80;
        r[7] = 1; // ancount 1
        r.extend_from_slice(&[0u8; 16]); // fake answer bytes
        let out = truncated(&r).unwrap();
        assert!(is_truncated(&out));
        assert_eq!(out.len(), query().len());
        assert_eq!(&out[6..8], &[0, 0]);
        assert!(!is_truncated(&r));
    }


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
        wire[3] |= 0x20;
        assert_eq!(empty_answer(&wire).unwrap()[3] & 0x20, 0);
        let pairs = rewrite_answers(&mut wire, "www.example.com", &mut pool, now).unwrap();
        assert_eq!(wire[3] & 0x20, 0);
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

    #[test]
    fn ctrl_roundtrip() {
        let q = query();
        let body = encode(DNS_QUERY, 77, &q);
        let (cmd, tag, wire) = decode(&body).unwrap();
        assert_eq!((cmd, tag), (DNS_QUERY, 77));
        assert_eq!(wire, &q[..]);
    }
}

// DNS/TCP server for truncated answers, bound to the tunnel-facing inside
// address of X. Plain blocking threads: the kernel delivers these connections
// through the tun device, so they need nothing from the daemon event loop.
