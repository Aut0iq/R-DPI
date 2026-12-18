t = open('/mnt/f/Proto/src/node.rs').read()

# --- imports ---
old = '''use std::collections::VecDeque;'''
new = '''use std::collections::{HashMap, VecDeque};'''
assert old in t
t = t.replace(old, new)

# --- wait() gains a third poll fd ---
old = '''fn wait(
    sock: &UdpSocket,
    other: Option<RawFd>,
    delay: Duration,
    cancel: Option<RawFd>,
) -> io::Result<(bool, bool)> {
    let event = |fd| libc::pollfd {
        fd,
        events: libc::POLLIN,
        revents: 0,
    };
    let mut fds = [
        event(sock.as_raw_fd()),
        event(other.unwrap_or(-1)),
        event(cancel.unwrap_or(-1)),
    ];'''
new = '''fn wait(
    sock: &UdpSocket,
    other: Option<RawFd>,
    other2: Option<RawFd>,
    delay: Duration,
    cancel: Option<RawFd>,
) -> io::Result<(bool, bool, bool)> {
    let event = |fd| libc::pollfd {
        fd,
        events: libc::POLLIN,
        revents: 0,
    };
    let mut fds = [
        event(sock.as_raw_fd()),
        event(other.unwrap_or(-1)),
        event(other2.unwrap_or(-1)),
        event(cancel.unwrap_or(-1)),
    ];'''
assert old in t
t = t.replace(old, new)

old = '''    if fds[2].revents != 0 {
        return Err(io::Error::new(io::ErrorKind::Interrupted, "client stopped"));
    }'''
new = '''    if fds[3].revents != 0 {
        return Err(io::Error::new(io::ErrorKind::Interrupted, "client stopped"));
    }'''
assert old in t
t = t.replace(old, new)

old = '''    Ok((fds[0].revents != 0, fds[1].revents != 0))
}'''
new = '''    Ok((
        fds[0].revents != 0,
        fds[1].revents != 0,
        fds[2].revents != 0,
    ))
}'''
assert old in t
t = t.replace(old, new)

# --- dial loop caller ---
old = '''            if !wait(
                sock,
                None,
                deadline.saturating_duration_since(Instant::now()),
                cancel,
            )?
            .0
            {
                continue;
            }'''
new = '''            if !wait(
                sock,
                None,
                None,
                deadline.saturating_duration_since(Instant::now()),
                cancel,
            )?
            .0
            {
                continue;
            }'''
assert old in t
t = t.replace(old, new)

# --- Circuit ctrl plumbing ---
old = '''    fn forward_tun_packet(&mut self, device: &Device) -> io::Result<()> {'''
new = '''    // Reliable control commands the endpoint transport accepted since the
    // last drain. DNS rides these.
    fn take_ctrl(&mut self) -> Vec<Vec<u8>> {
        match &mut self.payload {
            Payload::Endpoint(flow) => flow.ctrl_inbox.drain(..).collect(),
            _ => Vec::new(),
        }
    }

    fn send_ctrl(&mut self, device: &Device, command: &[u8]) -> io::Result<()> {
        if let Payload::Endpoint(flow) = &mut self.payload {
            if let Some(frame) = flow.ctrl(command, Instant::now()) {
                self.outbound(device, &frame)?;
            }
        }
        Ok(())
    }

    fn forward_tun_packet(&mut self, device: &Device) -> io::Result<()> {'''
assert old in t
t = t.replace(old, new)

open('/mnt/f/Proto/src/node.rs', 'w', newline='\n').write(t)
print('node stage 1 ok')
