t = open('/mnt/f/Proto/src/transport.rs').read()

# 1. Retry gains kind so retransmissions preserve the frame class
old = '''struct Retry {
    body: Vec<u8>,
    attempts: u8,
}'''
new = '''struct Retry {
    kind: Kind,
    body: Vec<u8>,
    attempts: u8,
}'''
assert old in t
t = t.replace(old, new)

# 2. CTRL receive: namespace participation + inbox for commands beyond READY
old = '''        match kind {
            Kind::Ctrl if !self.client && body == READY => {
                self.receive_base = self.receive_base.max(1);
                self.ready = true;
                self.probe_at = now + KEEPALIVE;
            }'''
new = '''        match kind {
            Kind::Ctrl if !self.client && body == READY => {
                self.receive_base = self.receive_base.max(1);
                self.ready = true;
                self.probe_at = now + KEEPALIVE;
            }
            Kind::Ctrl if self.ready => {
                let id = u64::from_be_bytes(body[..8].try_into().unwrap());
                if id >= self.receive_base + WINDOW {
                    return Ok(false);
                }
                if id >= self.receive_base && !self.received_ids.contains(&id) {
                    self.ctrl_inbox.push_back(body[8..].to_vec());
                    self.received_ids.insert(id);
                    while self.received_ids.remove(&self.receive_base) {
                        self.receive_base += 1;
                    }
                }
            }'''
assert old in t
t = t.replace(old, new)

# 3. inbox field
old = '''    ack_due: Option<Instant>,
    largest_at: Instant,'''
new = '''    ack_due: Option<Instant>,
    pub ctrl_inbox: VecDeque<Vec<u8>>,
    largest_at: Instant,'''
assert old in t
t = t.replace(old, new)

old = '''            ack_due: None,
            largest_at: now,'''
new = '''            ack_due: None,
            ctrl_inbox: VecDeque::new(),
            largest_at: now,'''
assert old in t
t = t.replace(old, new)

# 4. send_data learns the frame kind from the retry instead of guessing
old = '''    fn send_data(&mut self, data: Retry, now: Instant) -> Option<Vec<u8>> {
        let kind = if self.reliable { Kind::RelIp } else { Kind::Ip };
        let pn = self.end.next_pn();
        let packet = self.end.seal(kind, &data.body)?;
        if !self.reliable {
            // shortcut: unreliable tunnels rely on inner TCP for congestion
            // control, upgrade if UDP-only traffic needs fairness
            return Some(packet);
        }'''
new = '''    fn send_data(&mut self, data: Retry, now: Instant) -> Option<Vec<u8>> {
        let kind = data.kind;
        let reliable = self.reliable || kind == Kind::Ctrl;
        let pn = self.end.next_pn();
        let packet = self.end.seal(kind, &data.body)?;
        if !reliable {
            // shortcut: unreliable tunnels rely on inner TCP for congestion
            // control, upgrade if UDP-only traffic needs fairness
            return Some(packet);
        }'''
assert old in t
t = t.replace(old, new)

old = '''            retry: self.reliable.then_some(data),'''
new = '''            retry: reliable.then_some(data),'''
assert old in t
t = t.replace(old, new)

# 5. ip() constructs typed retry
old = '''        self.send_data(
            Retry {
                body: packet,
                attempts: 0,
            },
            now,
        )
    }'''
new = '''        let kind = if self.reliable { Kind::RelIp } else { Kind::Ip };
        self.send_data(
            Retry {
                kind,
                body: packet,
                attempts: 0,
            },
            now,
        )
    }

    // Reliable control message in the shared CTRL/REL_IP id space. DNS and
    // session management use this; delivery is at-most-once, order-free.
    pub fn ctrl(&mut self, command: &[u8], now: Instant) -> Option<Vec<u8>> {
        if !self.ready || !self.has_credit() || self.next_id >= self.peer_base + WINDOW {
            return None;
        }
        let mut body = self.next_id.to_be_bytes().to_vec();
        body.extend_from_slice(command);
        self.next_id += 1;
        self.send_data(
            Retry {
                kind: Kind::Ctrl,
                body,
                attempts: 0,
            },
            now,
        )
    }'''
assert old in t
t = t.replace(old, new)

open('/mnt/f/Proto/src/transport.rs', 'w', newline='\n').write(t)

# 6. wire.rs: ctrl length range
w = open('/mnt/f/Proto/src/wire.rs').read()
old = '(true, 5) if len == 9 => Some(Kind::Ctrl),'
new = '(true, 5) if (9..=MTU).contains(&len) => Some(Kind::Ctrl),'
assert old in w
w = w.replace(old, new)
open('/mnt/f/Proto/src/wire.rs', 'w', newline='\n').write(w)
print('transport+wire patched')
