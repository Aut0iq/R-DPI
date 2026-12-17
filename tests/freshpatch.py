src = open('/mnt/f/Proto/src/tcpnode.rs').read()

# both relay and exit: fresh carries its birth instant; stale fresh entries
# are cover-relayed or dropped after 5s without a valid hello
src = src.replace('''fn dial_tcp(''', '''// Fresh connections get this long to produce a valid hello; a browser or
// scanner that never does gets relayed to the cover or dropped.
const FRESH_TTL: Duration = Duration::from_secs(5);

fn dial_tcp(''', 1)

# --- relay: fresh becomes (Pipe, Instant) ---
src = src.replace('''    let mut stage = Stage::Idle;
    let mut fresh: Option<Pipe> = None;
    loop {
        up.ensure();''', '''    let mut stage = Stage::Idle;
    let mut fresh: Option<(Pipe, Instant)> = None;
    loop {
        up.ensure();
        if let Some((_, since)) = &fresh {
            if since.elapsed() >= FRESH_TTL {
                match (fresh.take(), &cfg.cover) {
                    (Some((pipe, _)), Some(target)) => cover_relay(pipe, target),
                    _ => {}
                }
            }
        }''', 1)

src = src.replace('''                        fresh = Some((pipe, Instant::now()));''', '''                        fresh = Some((pipe, Instant::now()));''')

# relay accept site stores tuple already (patched earlier) — fix fresh fd selection and uses
src = src.replace('''        let (fresh_fd, fresh_write) = match &fresh {
            Some(pipe) => (pipe.fd(), pipe.writable()),
            None => (-1, false),
        };
        let mut fds = [
            pollfd(listener.as_raw_fd(), false),
            pollfd(up_fd, up_write),
            pollfd(conn_fd, conn_write),
            pollfd(fresh_fd, fresh_write),
        ];
        wait(&mut fds, TICK)?;
        // 1. Accept client connections; one pending connection at a time.''', '''        let (fresh_fd, fresh_write) = match &fresh {
            Some((pipe, _)) => (pipe.fd(), pipe.writable()),
            None => (-1, false),
        };
        let mut fds = [
            pollfd(listener.as_raw_fd(), false),
            pollfd(up_fd, up_write),
            pollfd(conn_fd, conn_write),
            pollfd(fresh_fd, fresh_write),
        ];
        wait(&mut fds, TICK)?;
        // 1. Accept client connections; one pending connection at a time.''')

# relay step2 pipe access through tuple
src = src.replace('''            let broken = match &mut fresh {
                Some(pipe) => pipe.receive(&mut frames).is_err(),
                None => false,
            };
            if broken {
                match (fresh.take(), &cfg.cover) {
                    (Some(pipe), Some(target)) => cover_relay(pipe, target),
                    _ => {}
                }
            } else if let Some(frame) = frames.into_iter().next() {''', '''            let broken = match &mut fresh {
                Some((pipe, _)) => pipe.receive(&mut frames).is_err(),
                None => false,
            };
            if broken {
                match (fresh.take(), &cfg.cover) {
                    (Some((pipe, _)), Some(target)) => cover_relay(pipe, target),
                    _ => {}
                }
            } else if let Some(frame) = frames.into_iter().next() {''', 1)

src = src.replace('''                match hello {
                    Some((front_ex, back_ex, b1)) => {
                        if let Some(conn) = fresh.take() {
                            up.pipe = None;
                            stage = Stage::WaitUpstream {
                                conn,''', '''                match hello {
                    Some((front_ex, back_ex, b1)) => {
                        if let Some((conn, _)) = fresh.take() {
                            up.pipe = None;
                            stage = Stage::WaitUpstream {
                                conn,''', 1)

src = src.replace('''                    None => {
                        match (fresh.take(), &cfg.cover) {
                            (Some(pipe), Some(target)) => cover_relay(pipe, target),
                            _ => {}
                        }
                    }
                }
            }
        }
        // 3. Upstream: B2 answers or circuit data toward the client.''', '''                    None => {
                        match (fresh.take(), &cfg.cover) {
                            (Some((pipe, _)), Some(target)) => cover_relay(pipe, target),
                            _ => {}
                        }
                    }
                }
            }
        }
        // 3. Upstream: B2 answers or circuit data toward the client.''', 1)

# --- exit: same treatment ---
src = src.replace('''    let mut stage = XStage::Idle;
    let mut fresh: Option<Pipe> = None;
    let mut seen: VecDeque<(Instant, [u8; 32])> = VecDeque::new();
    loop {''', '''    let mut stage = XStage::Idle;
    let mut fresh: Option<(Pipe, Instant)> = None;
    let mut seen: VecDeque<(Instant, [u8; 32])> = VecDeque::new();
    loop {
        if let Some((_, since)) = &fresh {
            if since.elapsed() >= FRESH_TTL {
                match (fresh.take(), &cfg.cover) {
                    (Some((pipe, _)), Some(target)) => cover_relay(pipe, target),
                    _ => {}
                }
            }
        }''', 1)

src = src.replace('''        let (fresh_fd, fresh_write) = match &fresh {
            Some(pipe) => (pipe.fd(), pipe.writable()),
            None => (-1, false),
        };
        let tun_fd = match &stage {''', '''        let (fresh_fd, fresh_write) = match &fresh {
            Some((pipe, _)) => (pipe.fd(), pipe.writable()),
            None => (-1, false),
        };
        let tun_fd = match &stage {''', 1)

src = src.replace('''            let broken = match &mut fresh {
                Some(pipe) => pipe.receive(&mut frames).is_err(),
                None => false,
            };
            if broken {
                match (fresh.take(), &cfg.cover) {
                    (Some(pipe), Some(target)) => cover_relay(pipe, target),
                    _ => {}
                }
            } else if !frames.is_empty() {''', '''            let broken = match &mut fresh {
                Some((pipe, _)) => pipe.receive(&mut frames).is_err(),
                None => false,
            };
            if broken {
                match (fresh.take(), &cfg.cover) {
                    (Some((pipe, _)), Some(target)) => cover_relay(pipe, target),
                    _ => {}
                }
            } else if !frames.is_empty() {''', 1)

src = src.replace('''                    Some((conn_front, end, reply)) => {
                        if let Some(mut pipe) = fresh.take() {
                            pipe.queue(&reply, true);''', '''                    Some((conn_front, end, reply)) => {
                        if let Some((mut pipe, _)) = fresh.take() {
                            pipe.queue(&reply, true);''', 1)

src = src.replace('''                    None => {
                        match (fresh.take(), &cfg.cover) {
                            (Some(pipe), Some(target)) => cover_relay(pipe, target),
                            _ => {}
                        }
                    }
                }
            }
        }
        // 3. Circuit traffic.''', '''                    None => {
                        match (fresh.take(), &cfg.cover) {
                            (Some((pipe, _)), Some(target)) => cover_relay(pipe, target),
                            _ => {}
                        }
                    }
                }
            }
        }
        // 3. Circuit traffic.''', 1)

open('/mnt/f/Proto/src/tcpnode.rs','w').write(src)
print('fresh ok')
