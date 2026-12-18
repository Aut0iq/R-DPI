n = open('/mnt/f/Proto/src/node.rs').read()

# 1. Circuit fields
old = '''    front_limit: usize,
    back_limit: usize,
    // Endpoints: largest opaque E-frame the cascade can still carry.
    peer_limit: usize,
    limit_sent: Option<Instant>,
}'''
new = '''    front_limit: usize,
    back_limit: usize,
    // Endpoints: largest opaque E-frame the cascade can still carry.
    peer_limit: usize,
    limit_sent: Option<Instant>,
    // Jittered sends wait here; due times never decrease within the queue, so
    // per-stream ordering survives independent per-frame delays (spec section 7).
    queue: VecDeque<(Instant, bool, Vec<u8>)>,
    sched: Instant,
}'''
assert old in n
n = n.replace(old, new)

# 2. constructor
old = '''            front_limit: MAX_WIRE,
            back_limit: MAX_WIRE,
            peer_limit: usize::MAX,
            limit_sent: None,
        }
    }'''
new = '''            front_limit: MAX_WIRE,
            back_limit: MAX_WIRE,
            peer_limit: usize::MAX,
            limit_sent: None,
            queue: VecDeque::new(),
            sched: now,
        }
    }

    fn enqueue(&mut self, bytes: Vec<u8>, up: bool, jitter_ns: u64) {
        let earliest = Instant::now() + Duration::from_nanos(jitter_ns);
        let due = earliest.max(self.sched);
        self.sched = due;
        self.queue.push_back((due, up, bytes));
    }

    fn time_until_due(&self) -> Duration {
        self.queue
            .front()
            .map(|(due, ..)| due.saturating_duration_since(Instant::now()))
            .unwrap_or(TICK)
    }

    // Send every frame whose delay has passed. Returns nothing; callers use
    // time_until_due() right before waiting so just-enqueued frames still cap
    // the poll timeout.
    fn flush(&mut self, device: &Device, listener: &UdpSocket) -> io::Result<()> {
        loop {
            match self.queue.front() {
                None => return Ok(()),
                Some((due, ..)) if *due > Instant::now() => return Ok(()),
                _ => {}
            }
            let (_, up, bytes) = self.queue.pop_front().unwrap();
            let result = if up {
                match device {
                    Device::Upstream(sock) => send(sock, None, &bytes),
                    _ => Ok(()),
                }
            } else {
                send(listener, Some(self.peer), &bytes)
            };
            if let Err(e) = result {
                if e.raw_os_error() == Some(libc::EMSGSIZE) {
                    // The size checks at enqueue time already emit LIMIT; here
                    // the ceiling just tightens so following frames conform.
                    if up {
                        if let Device::Upstream(sock) = device {
                            shrink(sock, &mut self.back_limit, bytes.len());
                        }
                    } else {
                        shrink(listener, &mut self.front_limit, bytes.len());
                    }
                } else {
                    return Err(e);
                }
            }
        }
    }'''
assert old in n
n = n.replace(old, new)

# 3. relay forward path: enqueue instead of direct send
old = '''                let back_pad = back.pad_max();
                let Some(packet) = back.seal(Kind::Relay, &outer.body) else {
                    return Ok(false);
                };
                if packet.len() > self.back_limit {
                    self.offer_limit(listener, back_pad)?;
                    return Ok(true);
                }
                match send(up, None, &packet) {
                    Ok(()) => {}
                    Err(e) if e.raw_os_error() == Some(libc::EMSGSIZE) => {
                        shrink(up, &mut self.back_limit, packet.len());
                        self.offer_limit(listener, back_pad)?;
                        return Ok(true);
                    }
                    Err(e) => return Err(e),
                }
                true'''
new = '''                let back_pad = back.pad_max();
                let jitter = back.jitter_ns();
                let Some(packet) = back.seal(Kind::Relay, &outer.body) else {
                    return Ok(false);
                };
                let _ = up;
                if packet.len() > self.back_limit {
                    self.offer_limit(listener, back_pad)?;
                    return Ok(true);
                }
                self.enqueue(packet, true, jitter);
                true'''
assert old in n
n = n.replace(old, new)

# 4. outbound: enqueue instead of direct send
old = '''    fn outbound(&mut self, device: &Device, sock: &UdpSocket, inner: &[u8]) -> io::Result<()> {
        let Some(msg) = self.front.seal(Kind::Relay, inner) else {
            return Ok(());
        };
        if msg.len() > self.front_limit {
            // Reverse-path drop: the relay warns X; endpoints just drop, their
            // own inner ceiling should have prevented this once it settles.
            if let (Payload::Transit(back), Device::Upstream(up)) = (&mut self.payload, device) {
                if self
                    .limit_sent
                    .is_none_or(|at| at.elapsed() >= Duration::from_secs(1))
                {
                    self.limit_sent = Some(Instant::now());
                    let value = self
                        .front_limit
                        .saturating_sub(27 + self.front.pad_max())
                        .min(u16::MAX as usize) as u16;
                    if let Some(frame) = back.seal(Kind::Limit, &value.to_be_bytes()) {
                        send(up, None, &frame)?;
                    }
                }
            }
            return Ok(());
        }
        match send(sock, Some(self.peer), &msg) {
            Ok(()) => {}
            Err(e) if e.raw_os_error() == Some(libc::EMSGSIZE) => {
                shrink(sock, &mut self.front_limit, msg.len());
            }
            Err(e) => return Err(e),
        }
        Ok(())
    }'''
new = '''    fn outbound(&mut self, device: &Device, inner: &[u8]) -> io::Result<()> {
        let jitter = self.front.jitter_ns();
        let Some(msg) = self.front.seal(Kind::Relay, inner) else {
            return Ok(());
        };
        if msg.len() > self.front_limit {
            // Reverse-path drop: the relay warns X; endpoints just drop, their
            // own inner ceiling should have prevented this once it settles.
            if let (Payload::Transit(back), Device::Upstream(up)) = (&mut self.payload, device) {
                if self
                    .limit_sent
                    .is_none_or(|at| at.elapsed() >= Duration::from_secs(1))
                {
                    self.limit_sent = Some(Instant::now());
                    let value = self
                        .front_limit
                        .saturating_sub(27 + self.front.pad_max())
                        .min(u16::MAX as usize) as u16;
                    if let Some(frame) = back.seal(Kind::Limit, &value.to_be_bytes()) {
                        send(up, None, &frame)?;
                    }
                }
            }
            return Ok(());
        }
        self.enqueue(msg, false, jitter);
        Ok(())
    }'''
assert old in n
n = n.replace(old, new)

# 5. outbound call sites lose the sock argument
n = n.replace('self.outbound(device, sock, &inner)?;', 'self.outbound(device, &inner)?;')
n = n.replace('self.outbound(device, sock, &msg)?;', 'self.outbound(device, &msg)?;')
n = n.replace('return active.outbound(&self.device, &self.sock, &frame.body);', 'return active.outbound(&self.device, &frame.body);')

open('/mnt/f/Proto/src/node.rs', 'w', newline='\n').write(n)
print('node circuit patched')
