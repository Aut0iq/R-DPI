# nftsplit: expose raw script runner for element deletion
n = open('/mnt/f/Proto/src/nftsplit.rs').read()
old = '''fn run_nft(script: &str) -> std::io::Result<()> {'''
new = '''pub fn run_script(script: &str) -> std::io::Result<()> {
    run_nft(script)
}

fn run_nft(script: &str) -> std::io::Result<()> {'''
assert old in n
n = n.replace(old, new)
open('/mnt/f/Proto/src/nftsplit.rs', 'w', newline='\n').write(n)

t = open('/mnt/f/Proto/src/node.rs').read()

# --- run_once signature + split threading ---
old = '''    pub fn run_once(
        &self,
        sock: &UdpSocket,
        cancel: Option<RawFd>,
        ready: impl FnOnce(),
        dns: Option<&UdpSocket>,
    ) -> io::Result<()> {'''
new = '''    pub fn run_once(
        &self,
        sock: &UdpSocket,
        cancel: Option<RawFd>,
        ready: impl FnOnce(),
        dns: Option<&UdpSocket>,
        mut split: Option<&mut Split>,
    ) -> io::Result<()> {'''
assert old in t, 'run_once sig'
t = t.replace(old, new)

# --- response processing: rewrite through split before answering ---
old = '''                } else {
                    let _ = stub.send_to(wire, from);
                }'''
new = '''                } else {
                    let wire = match split.as_deref_mut() {
                        Some(s) => s.process_response(&query, wire),
                        None => wire.to_vec(),
                    };
                    let _ = stub.send_to(&wire, from);
                }'''
assert old in t, 'response rewrite'
t = t.replace(old, new)

# --- upkeep each loop iteration, next to the deadline sweep ---
old = '''            if let Some(stub) = dns {
                let now = Instant::now();
                let stale: Vec<u16> = stub_pending'''
new = '''            if let Some(s) = split.as_deref_mut() {
                s.upkeep();
            }
            if let Some(stub) = dns {
                let now = Instant::now();
                let stale: Vec<u16> = stub_pending'''
assert old in t, 'upkeep'
t = t.replace(old, new)

# --- client(): policy plumbing ---
old = '''pub fn client(
    remote: SocketAddr,
    tun: Tun,
    keys: Keys,
    reliable: bool,
    dns: Option<SocketAddr>,
) -> io::Result<()> {
    let client = Client::new(tun, keys, reliable);
    // The stub listens on loopback; the system resolver is pointed at it.
    let stub = match dns {
        Some(bind) => {
            let sock = UdpSocket::bind(bind)?;
            sock.set_nonblocking(true)?;
            eprintln!("dns stub on {bind}");
            Some(sock)
        }
        None => None,
    };
    loop {
        let sock = connect(remote)?;
        if let Err(e) = client.run_once(&sock, None, || eprintln!("C: end-to-end session ready"), stub.as_ref())
        {
            if e.kind() != io::ErrorKind::TimedOut {
                return Err(e);
            }
        }
        eprintln!("C: session expired or handshake timed out; reconnecting");
        std::thread::sleep(Duration::from_secs(1));
    }
}'''
new = '''pub fn client(
    remote: SocketAddr,
    tun: Tun,
    keys: Keys,
    reliable: bool,
    dns: Option<SocketAddr>,
    split: Option<Split>,
) -> io::Result<()> {
    if split.is_some() && dns.is_none() {
        return Err(io::Error::other(
            "split tunneling requires the DNS stub: pass --dns too",
        ));
    }
    let tun_name = tun.name().to_string();
    let client = Client::new(tun, keys, reliable);
    // The stub listens on loopback; the system resolver is pointed at it.
    let stub = match dns {
        Some(bind) => {
            let sock = UdpSocket::bind(bind)?;
            sock.set_nonblocking(true)?;
            eprintln!("dns stub on {bind}");
            Some(sock)
        }
        None => None,
    };
    let mut split = split;
    let _ = tun_name;
    loop {
        let sock = connect(remote)?;
        if let Err(e) = client.run_once(
            &sock,
            None,
            || eprintln!("C: end-to-end session ready"),
            stub.as_ref(),
            split.as_mut(),
        ) {
            if e.kind() != io::ErrorKind::TimedOut {
                return Err(e);
            }
        }
        eprintln!("C: session expired or handshake timed out; reconnecting");
        std::thread::sleep(Duration::from_secs(1));
    }
}'''
assert old in t, 'client fn'
t = t.replace(old, new)
open('/mnt/f/Proto/src/node.rs', 'w', newline='\n').write(t)
print('integration stage 2 ok')
