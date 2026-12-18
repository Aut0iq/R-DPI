cur = open('/mnt/f/Proto/src/dns.rs').read().split('\n')

# head: lines 1..90 (decode fn end, index 0..89), keep through the blank line
head = '\n'.join(cur[:90])

# extract the test module from the broken file: from '#[cfg(test)]' line to
# the second 'pub fn tcp_server' occurrence
text = '\n'.join(cur)
tstart = text.index('#[cfg(test)]')
second_tcp = text.index('pub fn tcp_server', tstart)
tests = text[tstart:second_tcp].rstrip() + '\n'

middle = '''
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

'''
out = head.rstrip() + '\n' + middle + tests
open('/mnt/f/Proto/src/dns.rs', 'w', newline='\n').write(out)
print('dns.rs rebuilt, lines:', out.count('\n'))
