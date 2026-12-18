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
                let response = forward_udp(upstream, &query).or_else(|| servfail(&query));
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

// One synchronous UDP exchange with the upstream resolver.
pub fn forward_udp(upstream: std::net::SocketAddr, query: &[u8]) -> Option<Vec<u8>> {
    let bind = if upstream.is_ipv4() { "0.0.0.0:0" } else { "[::]:0" };
    let sock = std::net::UdpSocket::bind(bind).ok()?;
    sock.set_read_timeout(Some(std::time::Duration::from_secs(4))).ok()?;
    sock.connect(upstream).ok()?;
    sock.send(query).ok()?;
    let mut buf = [0u8; 8192];
    let n = sock.recv(&mut buf).ok()?;
    let wire = &buf[..n];
    // Answer must echo the query id, anything else is noise or worse.
    (id_of(wire) == id_of(query)).then(|| wire.to_vec())
}

// One blocking DNS/TCP exchange with the resolver inside the tunnel. Runs on
// its own thread: the query crosses the cascade as ordinary IP traffic.
pub fn tcp_query(query: &[u8]) -> Option<Vec<u8>> {
    use std::io::{Read, Write};
    let server = std::net::SocketAddr::from((X_INSIDE, 53));
    let mut stream = std::net::TcpStream::connect_timeout(&server, std::time::Duration::from_secs(4)).ok()?;
    stream.set_read_timeout(Some(std::time::Duration::from_secs(5))).ok()?;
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
    Some(response)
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
