t = open('/mnt/f/Proto/src/node.rs').read()

# --- Server struct: resolver state ---
old = '''struct Server {
    sock: UdpSocket,
    device: Device,
    keys: Keys,
    active: Option<Circuit>,
    pending: Option<Pending>,
    seen: VecDeque<(Instant, [u8; 32])>,
    next_init: Instant,
}'''
new = '''struct Server {
    sock: UdpSocket,
    device: Device,
    keys: Keys,
    active: Option<Circuit>,
    pending: Option<Pending>,
    seen: VecDeque<(Instant, [u8; 32])>,
    next_init: Instant,
    // Exit-side DNS service: connected upstream socket plus the outstanding
    // query table keyed by the rewritten wire id.
    dns_up: Option<UdpSocket>,
    dns_pending: HashMap<u16, (u16, u16, Instant)>,
    dns_next: u16,
}'''
assert old in t, 'server struct'
t = t.replace(old, new)

# --- Server::run: dns wiring ---
old = '''            let (network, local) = wait(&self.sock, fd, delay.min(cap), None)?;
            if local {
                match &self.device {
                    Device::Upstream(up) => {
                        if let Some((_, data)) = receive(up)? {
                            self.upstream(&data)?;
                        }
                    }
                    Device::Local { .. } => {
                        if let Some(active) = &mut self.active {
                            active.forward_tun_packet(&self.device)?;
                        }
                    }
                }
            }
            if network {
                if let Some((peer, data)) = receive(&self.sock)? {
                    self.front(peer, data)?;
                }
            }
        }
    }'''
new = '''            let dns_fd = self.dns_up.as_ref().map(|s| s.as_raw_fd());
            let (network, local, dns_event) =
                wait(&self.sock, fd, dns_fd, delay.min(cap), None)?;
            if local {
                match &self.device {
                    Device::Upstream(up) => {
                        if let Some((_, data)) = receive(up)? {
                            self.upstream(&data)?;
                        }
                    }
                    Device::Local { .. } => {
                        if let Some(active) = &mut self.active {
                            active.forward_tun_packet(&self.device)?;
                        }
                    }
                }
            }
            if network {
                if let Some((peer, data)) = receive(&self.sock)? {
                    self.front(peer, data)?;
                }
            }
            self.dns_sweep();
            // Queries arriving inside the end-to-end channel.
            if let Some(active) = &mut self.active {
                for msg in active.take_ctrl() {
                    let Some((cmd, tag, wire)) = crate::dns::decode(&msg) else {
                        continue;
                    };
                    if cmd != crate::dns::DNS_QUERY {
                        continue;
                    }
                    let Some(up) = &self.dns_up else { continue };
                    let Some(orig) = crate::dns::id_of(wire) else { continue };
                    let id = self.dns_next;
                    self.dns_next = self.dns_next.wrapping_add(1);
                    let mut wire = wire.to_vec();
                    wire[..2].copy_from_slice(&id.to_be_bytes());
                    if up.send(&wire).is_ok() {
                        self.dns_pending.insert(id, (tag, orig, Instant::now()));
                    }
                }
            }
            if dns_event {
                self.dns_upstream_incoming()?;
            }
        }
    }

    fn dns_sweep(&mut self) {
        let now = Instant::now();
        self.dns_pending
            .retain(|_, (_, _, at)| now.duration_since(*at) < Duration::from_secs(5));
    }

    fn dns_upstream_incoming(&mut self) -> io::Result<()> {
        let mut answers = Vec::new();
        if let Some(up) = &self.dns_up {
            loop {
                let mut buf = [0u8; 8192];
                match up.recv(&mut buf) {
                    Ok(n) => {
                        let wire = &buf[..n];
                        let Some(id) = crate::dns::id_of(wire) else { continue };
                        let Some((tag, orig, _)) = self.dns_pending.remove(&id) else {
                            continue;
                        };
                        let mut wire = wire.to_vec();
                        wire[..2].copy_from_slice(&orig.to_be_bytes());
                        answers.push((tag, wire));
                    }
                    Err(e) if transient(&e) => break,
                    Err(e) => return Err(e),
                }
            }
        }
        if let Some(active) = &mut self.active {
            for (tag, wire) in answers {
                let wire = if wire.len() > crate::dns::CTRL_CAP {
                    // Too big for one CTRL frame: the truncation bit sends the
                    // stub to the DNS/TCP service inside the tunnel.
                    match crate::dns::truncated(&wire) {
                        Some(short) => short,
                        None => continue,
                    }
                } else {
                    wire
                };
                let cmd = crate::dns::encode(crate::dns::DNS_RESPONSE, tag, &wire);
                active.send_ctrl(&self.device, &cmd)?;
            }
        }
        Ok(())
    }'''
assert old in t, 'server run'
t = t.replace(old, new)

# --- serve() and exit() signatures ---
old = '''fn serve(bind: SocketAddr, keys: Keys, device: Device) -> io::Result<()> {
    let sock = UdpSocket::bind(bind)?;
    pmtudisc(&sock);
    sock.set_nonblocking(true)?;
    eprintln!("listening on {bind}");
    Server {
        sock,
        keys,
        device,
        active: None,
        pending: None,
        seen: VecDeque::new(),
        next_init: Instant::now(),
    }
    .run()
}'''
new = '''fn serve(
    bind: SocketAddr,
    keys: Keys,
    device: Device,
    dns_up: Option<UdpSocket>,
) -> io::Result<()> {
    let sock = UdpSocket::bind(bind)?;
    pmtudisc(&sock);
    sock.set_nonblocking(true)?;
    eprintln!("listening on {bind}");
    Server {
        sock,
        keys,
        device,
        active: None,
        pending: None,
        seen: VecDeque::new(),
        next_init: Instant::now(),
        dns_up,
        dns_pending: HashMap::new(),
        dns_next: 1,
    }
    .run()
}'''
assert old in t, 'serve'
t = t.replace(old, new)

old = '''pub fn relay(bind: SocketAddr, exit: SocketAddr, keys: Keys) -> io::Result<()> {
    let up = connect(exit)?;
    if bind.port() == exit.port()
        && bind.ip().is_unspecified()
        && up.local_addr()?.ip() == exit.ip()
    {
        return Err(io::Error::other(
            "relay loop: exit points to local listener",
        ));
    }
    serve(bind, keys, Device::Upstream(up))
}

pub fn exit(bind: SocketAddr, tun: Tun, keys: Keys, reliable: bool) -> io::Result<()> {
    serve(
        bind,
        keys,
        Device::Local {
            tun,
            client: false,
            reliable,
        },
    )
}'''
new = '''pub fn relay(bind: SocketAddr, exit: SocketAddr, keys: Keys) -> io::Result<()> {
    let up = connect(exit)?;
    if bind.port() == exit.port()
        && bind.ip().is_unspecified()
        && up.local_addr()?.ip() == exit.ip()
    {
        return Err(io::Error::other(
            "relay loop: exit points to local listener",
        ));
    }
    serve(bind, keys, Device::Upstream(up), None)
}

pub fn exit(
    bind: SocketAddr,
    tun: Tun,
    keys: Keys,
    reliable: bool,
    dns_upstream: Option<SocketAddr>,
) -> io::Result<()> {
    let dns_up = match dns_upstream {
        Some(upstream) => {
            let sock = connect(upstream)?;
            // Truncated-answer fallback: DNS/TCP on the tunnel inside address,
            // reachable only through the tunnel itself. The constant matches
            // the addressing install.sh gives rdpi0.
            std::thread::spawn(move || {
                let bind = SocketAddr::from((crate::dns::X_INSIDE, 53));
                if let Err(e) = crate::dns::tcp_server(bind, upstream) {
                    eprintln!("dns tcp service on {} failed: {e}", bind);
                }
            });
            eprintln!("dns resolver via {upstream}");
            Some(sock)
        }
        None => None,
    };
    serve(
        bind,
        keys,
        Device::Local {
            tun,
            client: false,
            reliable,
        },
        dns_up,
    )
}'''
assert old in t, 'exit'
t = t.replace(old, new)

open('/mnt/f/Proto/src/node.rs', 'w', newline='\n').write(t)
print('node stage 3 ok')
