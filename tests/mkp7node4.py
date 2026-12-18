# tcp_query helper + X_INSIDE constant in dns.rs
t = open('/mnt/f/Proto/src/dns.rs').read()

old = '''pub const CTRL_CAP: usize = 1100;'''
new = '''pub const CTRL_CAP: usize = 1100;

// Tunnel inside address of X, matching what install.sh assigns to rdpi0.
// The DNS/TCP service listens there; reachable only through the tunnel.
pub const X_INSIDE: [u8; 4] = [10, 77, 0, 1];'''
assert old in t
t = t.replace(old, new)

# append tcp_query before tests
marker = '\n#[cfg(test)]'
add = '''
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

#[cfg(test)]'''
assert marker in t
t = t.replace(marker, add, 1)
open('/mnt/f/Proto/src/dns.rs', 'w', newline='\n').write(t)
print('dns tcp_query ok')
