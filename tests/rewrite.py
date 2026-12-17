path = r'F:\Proto\src\tcpnode.rs'
src = open(path, encoding='utf-8').read()
start = src.find('// ---------------------------------------------------------------- relay')
endmark = '// ---------------------------------------------------------------- exit'
end = src.find(endmark)
assert start > 0 and end > start

relay = '''// ---------------------------------------------------------------- relay

enum Stage {
    Idle,
    WaitExit {
        conn: Pipe,
        front_ex: Box<Exchange>,
        back_ex: Box<Exchange>,
        since: Instant,
    },
    Active(Link),
}

struct Link {
    conn: Pipe,
    front: Channel,
    back: Channel,
    created: Instant,
    last_in: Instant,
}

impl Link {
    fn expired(&self) -> bool {
        self.created.elapsed() >= LIFETIME_SERVER
            || self.last_in.elapsed() >= IDLE
            || self.front.next_pn() >= (1 << 32) - 1
    }
}

struct Upstream {
    pipe: Option<Pipe>,
    retry_at: Instant,
    remote: SocketAddr,
}

impl Upstream {
    fn ensure(&mut self) {
        if self.pipe.is_some() || Instant::now() < self.retry_at {
            return;
        }
        if let Ok(stream) = TcpStream::connect_timeout(&self.remote, Duration::from_secs(3)) {
            if let Ok(pipe) = Pipe::new(stream) {
                eprintln!("R: upstream connected");
                self.pipe = Some(pipe);
                return;
            }
        }
        self.retry_at = Instant::now() + Duration::from_secs(2);
    }
}

pub fn relay(bind: SocketAddr, exit: SocketAddr, keys: Keys) -> io::Result<()> {
    let listener = TcpListener::bind(bind)?;
    listener.set_nonblocking(true)?;
    eprintln!("listening on {bind} (tcp)");
    let mut up = Upstream {
        pipe: None,
        retry_at: Instant::now(),
        remote: exit,
    };
    let mut stage = Stage::Idle;
    let mut fresh: Option<Pipe> = None;
    loop {
        up.ensure();
        match &stage {
            Stage::WaitExit { since, .. } if since.elapsed() >= PENDING => {
                stage = Stage::Idle;
            }
            Stage::Active(link) if link.expired() => {
                stage = Stage::Idle;
            }
            _ => {}
        }
        let (conn_fd, conn_write) = match &stage {
            Stage::WaitExit { conn, .. } => (conn.fd(), conn.writable()),
            Stage::Active(link) => (link.conn.fd(), link.conn.writable()),
            Stage::Idle => (-1, false),
        };
        let (up_fd, up_write) = match &up.pipe {
            Some(pipe) => (pipe.fd(), pipe.writable()),
            None => (-1, false),
        };
        let (fresh_fd, fresh_write) = match &fresh {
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
        // 1. Accept client connections; one pending connection at a time.
        if fds[0].revents & libc::POLLIN != 0 {
            match listener.accept() {
                Ok((stream, _)) => {
                    if let Ok(pipe) = Pipe::new(stream) {
                        fresh = Some(pipe);
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => {}
                Err(e) => return Err(e),
            }
        }
        // 2. The fresh connection's first frame must be a valid A1. Noise
        //    authentication plus the stream handshake make injection or
        //    replay impractical, so a valid hello may replace any stage.
        if fds[3].revents & (libc::POLLIN | libc::POLLHUP | libc::POLLERR) != 0 {
            let mut frames = Vec::new();
            let broken = match &mut fresh {
                Some(pipe) => pipe.receive(&mut frames).is_err(),
                None => false,
            };
            if broken {
                fresh = None;
            } else if let Some(frame) = frames.into_iter().next() {
                let hello = keys
                    .front
                    .accept(&frame)
                    .and_then(|(front_ex, child)| {
                        keys.back
                            .initiate(&child)
                            .map(|(back_ex, b1)| (front_ex, back_ex, b1))
                    });
                match (hello, up.pipe.is_some()) {
                    (Some((front_ex, back_ex, b1)), true) => {
                        if let Some(conn) = fresh.take() {
                            if let Some(pipe) = &mut up.pipe {
                                pipe.queue(&b1, true);
                                let _ = pipe.flush();
                            }
                            eprintln!("R: handshake started");
                            stage = Stage::WaitExit {
                                conn,
                                front_ex: Box::new(front_ex),
                                back_ex: Box::new(back_ex),
                                since: Instant::now(),
                            };
                        }
                    }
                    _ => {
                        fresh = None;
                    }
                }
            }
        }
        // 3. Upstream: B2 answers or circuit data toward the client.
        if fds[1].revents & libc::POLLOUT != 0 {
            let broken = match &mut up.pipe {
                Some(pipe) => pipe.flush().is_err(),
                None => false,
            };
            if broken {
                up.pipe = None;
                stage = Stage::Idle;
                continue;
            }
        }
        if fds[1].revents & (libc::POLLIN | libc::POLLHUP | libc::POLLERR) != 0 {
            let mut frames = Vec::new();
            let broken = match &mut up.pipe {
                Some(pipe) => pipe.receive(&mut frames).is_err(),
                None => false,
            };
            if broken {
                up.pipe = None;
                stage = Stage::Idle;
                continue;
            }
            for frame in frames {
                let mut advance = false;
                match &mut stage {
                    Stage::WaitExit {
                        conn,
                        front_ex,
                        back_ex,
                        since,
                    } => {
                        if let Some((back, e2)) = keys.back.finish(back_ex, &frame) {
                            if let Some((front, a2)) =
                                keys.front.answer(*front_ex.clone_box_hack(), &e2)
                            {
                                let _ = since;
                                conn.queue(&a2, true);
                                let _ = conn.flush();
                                eprintln!("session established (tcp)");
                                stage = Stage::Active(Link {
                                    conn: std::mem::replace(conn, unsafe { std::mem::zeroed() }),
                                    front,
                                    back,
                                    created: Instant::now(),
                                    last_in: Instant::now(),
                                });
                                advance = true;
                            }
                        }
                    }
                    Stage::Active(link) => {
                        if let Some(inner) = link.back.open(&frame) {
                            seal(&mut link.conn, &mut link.front, &inner.body, false);
                            link.last_in = Instant::now();
                        }
                    }
                    Stage::Idle => {}
                }
                let _ = advance;
            }
        }
        // 4. Client connection: flushes and relay data upstream.
        if fds[2].revents & libc::POLLOUT != 0 {
            let broken = match &mut stage {
                Stage::WaitExit { conn, .. } => conn.flush().is_err(),
                Stage::Active(link) => link.conn.flush().is_err(),
                Stage::Idle => false,
            };
            if broken {
                stage = Stage::Idle;
                continue;
            }
        }
        if fds[2].revents & (libc::POLLIN | libc::POLLHUP | libc::POLLERR) != 0 {
            let mut frames = Vec::new();
            let broken = match &mut stage {
                Stage::WaitExit { conn, .. } => conn.receive(&mut frames).is_err(),
                Stage::Active(link) => link.conn.receive(&mut frames).is_err(),
                Stage::Idle => false,
            };
            if broken {
                stage = Stage::Idle;
                continue;
            }
            for frame in frames {
                if let Stage::Active(link) = &mut stage {
                    if let Some(outer) = link.front.open(&frame) {
                        if let Some(pipe) = &mut up.pipe {
                            seal(pipe, &mut link.back, &outer.body, false);
                            link.last_in = Instant::now();
                        }
                    }
                }
            }
        }
    }
}

'''
src = src[:start] + relay + src[end:]
open(path, 'w', encoding='utf-8', newline='\n').write(src)
print('relay rewritten')
