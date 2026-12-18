n = open('/mnt/f/Proto/src/node.rs').read()

# client loop
old = '''        let mut notify = Some(ready);
        while !active.expired(true) {
            let (fd, delay) = active.prepare(&self.device, sock)?;
            if matches!(&active.payload, Payload::Endpoint(t) if t.ready) {
                if let Some(f) = notify.take() {
                    f();
                }
            }
            let (network, local) = wait(sock, fd, delay, cancel)?;'''
new = '''        let mut notify = Some(ready);
        while !active.expired(true) {
            let (fd, delay) = active.prepare(&self.device, sock)?;
            active.flush(&self.device, sock)?;
            if matches!(&active.payload, Payload::Endpoint(t) if t.ready) {
                if let Some(f) = notify.take() {
                    f();
                }
            }
            let cap = active.time_until_due();
            let (network, local) = wait(sock, fd, delay.min(cap), cancel)?;'''
assert old in n
n = n.replace(old, new)

# server loop
old = '''            let (fd, delay) = match (&mut self.active, &self.device) {
                (Some(active), device) => active.prepare(device, &self.sock)?,
                (None, Device::Upstream(up)) => (Some(up.as_raw_fd()), TICK),
                (None, Device::Local { .. }) => (None, TICK),
            };
            let (network, local) = wait(&self.sock, fd, delay, None)?;'''
new = '''            let (fd, delay) = match (&mut self.active, &self.device) {
                (Some(active), device) => active.prepare(device, &self.sock)?,
                (None, Device::Upstream(up)) => (Some(up.as_raw_fd()), TICK),
                (None, Device::Local { .. }) => (None, TICK),
            };
            let mut cap = TICK;
            if let Some(active) = &mut self.active {
                active.flush(&self.device, &self.sock)?;
                cap = active.time_until_due();
            }
            let (network, local) = wait(&self.sock, fd, delay.min(cap), None)?;'''
assert old in n
n = n.replace(old, new)

open('/mnt/f/Proto/src/node.rs', 'w', newline='\n').write(n)
print('loops patched')
