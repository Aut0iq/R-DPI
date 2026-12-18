t = open('/mnt/f/Proto/src/node.rs').read()

# --- run_once: dns param + stub integration ---
old = '''    pub fn run_once(
        &self,
        sock: &UdpSocket,
        cancel: Option<RawFd>,
        ready: impl FnOnce(),
    ) -> io::Result<()> {
        sock.set_nonblocking(true)?;
        let Some(mut active) = dial(sock, sock.peer_addr()?, &self.device, &self.keys, cancel)?
        else {
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "handshake timed out",
            ));
        };
        let mut notify = Some(ready);
        while !active.expired(true) {
            let (fd, delay) = active.prepare(&self.device)?;
            active.flush(&self.device, sock)?;
            if matches!(&active.payload, Payload::Endpoint(t) if t.ready) {
                if let Some(f) = notify.take() {
                    f();
                }
            }
            let cap = active.time_until_due();
            let (network, local) = wait(sock, fd, delay.min(cap), cancel)?;
            if local {
                active.forward_tun_packet(&self.device)?;
            }
            if network {
                if let Some((peer, data)) = receive(sock)? {
                    active.inbound(&self.device, sock, peer, &data)?;
                }
            }
        }
        Ok(())
    }'''
new = '''    pub fn run_once(
        &self,
        sock: &UdpSocket,
        cancel: Option<RawFd>,
        ready: impl FnOnce(),
        dns: Option<&UdpSocket>,
    ) -> io::Result<()> {
        sock.set_nonblocking(true)?;
        let Some(mut active) = dial(sock, sock.peer_addr()?, &self.device, &self.keys, cancel)?
        else {
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "handshake timed out",
            ));
        };
        let mut notify = Some(ready);
        // tag -> (querier address, original query for SERVFAIL/TCP retry, since)
        let mut stub_pending: HashMap<u16, (SocketAddr, Vec<u8>, Instant)> = HashMap::new();
        let mut tag_next: u16 = 1;
        let dns_fd = dns.map(|s| s.as_raw_fd());
        while !active.expired(true) {
            let (fd, delay) = active.prepare(&self.device)?;
            active.flush(&self.device, sock)?;
            if matches!(&active.payload, Payload::Endpoint(t) if t.ready) {
                if let Some(f) = notify.take() {
                    f();
                }
            }
            if let Some(stub) = dns {
                let now = Instant::now();
                let stale: Vec<u16> = stub_pending
                    .iter()
                    .filter(|(_, (_, _, at))| now.duration_since(*at) > Duration::from_secs(5))
                    .map(|(tag, _)| *tag)
                    .collect();
                for tag in stale {
                    if let Some((from, query, _)) = stub_pending.remove(&tag) {
                        if let Some(fail) = crate::dns::servfail(&query) {
                            let _ = stub.send_to(&fail, from);
                        }
                    }
                }
            }
            let cap = active.time_until_due();
            let (network, local, dns_event) = wait(sock, fd, dns_fd, delay.min(cap), cancel)?;
            if local {
                active.forward_tun_packet(&self.device)?;
            }
            if network {
                if let Some((peer, data)) = receive(sock)? {
                    active.inbound(&self.device, sock, peer, &data)?;
                }
            }
            // Answers to DNS queries riding the end-to-end channel.
            for msg in active.take_ctrl() {
                let Some((cmd, tag, wire)) = crate::dns::decode(&msg) else {
                    continue;
                };
                if cmd != crate::dns::DNS_RESPONSE {
                    continue;
                }
                let Some(stub) = dns else { continue };
                let Some((from, query, _)) = stub_pending.remove(&tag) else {
                    continue;
                };
                if crate::dns::is_truncated(wire) {
                    // Rare big answers: retry once over DNS/TCP inside the
                    // tunnel; the helper thread is a plain network client and
                    // its packets reach X through the tun like any other.
                    if let Ok(clone) = stub.try_clone() {
                        std::thread::spawn(move || {
                            if let Some(answer) = crate::dns::tcp_query(&query) {
                                let _ = clone.send_to(&answer, from);
                            }
                        });
                    }
                } else {
                    let _ = stub.send_to(wire, from);
                }
            }
            if dns_event {
                let stub = dns.unwrap();
                loop {
                    let mut buf = [0u8; 4096];
                    match stub.recv_from(&mut buf) {
                        Ok((n, from)) => {
                            let query = buf[..n].to_vec();
                            let is_ready =
                                matches!(&active.payload, Payload::Endpoint(t) if t.ready);
                            if !is_ready {
                                // No silent fallback to the provider resolver,
                                // ever: the honest failure is SERVFAIL.
                                if let Some(fail) = crate::dns::servfail(&query) {
                                    let _ = stub.send_to(&fail, from);
                                }
                                continue;
                            }
                            let tag = tag_next;
                            tag_next = tag_next.wrapping_add(1).max(1);
                            let cmd = crate::dns::encode(crate::dns::DNS_QUERY, tag, &query);
                            active.send_ctrl(&self.device, &cmd)?;
                            stub_pending.insert(tag, (from, query, Instant::now()));
                        }
                        Err(e) if transient(&e) => break,
                        Err(e) => return Err(e),
                    }
                }
            }
        }
        Ok(())
    }'''
assert old in t, 'run_once anchor'
t = t.replace(old, new)

# --- client(): dns stub socket creation ---
old = '''pub fn client(remote: SocketAddr, tun: Tun, keys: Keys, reliable: bool) -> io::Result<()> {
    let client = Client::new(tun, keys, reliable);
    loop {
        let sock = connect(remote)?;
        if let Err(e) = client.run_once(&sock, None, || eprintln!("C: end-to-end session ready")) {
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
assert old in t, 'client anchor'
t = t.replace(old, new)

open('/mnt/f/Proto/src/node.rs', 'w', newline='\n').write(t)
print('node stage 2 ok')
