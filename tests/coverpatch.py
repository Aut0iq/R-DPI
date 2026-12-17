src = open('/mnt/f/Proto/src/stream.rs').read()

src = src.replace('''pub struct Pipe {
    stream: TcpStream,
    input: VecDeque<u8>,
    output: VecDeque<u8>,
    raw: VecDeque<u8>,
    shape: Option<(String, bool)>,
    skip: usize,
    hello_pending: bool,
}''', '''pub struct Pipe {
    stream: TcpStream,
    input: VecDeque<u8>,
    output: VecDeque<u8>,
    raw: VecDeque<u8>,
    shape: Option<(String, bool)>,
    skip: usize,
    hello_pending: bool,
    tap: Option<Vec<u8>>,
}''')

src = src.replace('''            shape: None,
            skip: 0,
            hello_pending: false,
        };''', '''            shape: None,
            skip: 0,
            hello_pending: false,
            tap: None,
        };''')

src = src.replace('''    pub fn fd(&self) -> RawFd {
        self.stream.as_raw_fd()
    }''', '''    pub fn fd(&self) -> RawFd {
        self.stream.as_raw_fd()
    }

    // Exact wire bytes received so far, capped; the probe relay replays them
    // to the cover site so the splice starts mid-conversation correctly.
    pub fn enable_tap(&mut self) {
        self.tap = Some(Vec::new());
    }

    pub fn take_tap(&mut self) -> Vec<u8> {
        self.tap.take().unwrap_or_default()
    }

    pub fn into_stream(self) -> TcpStream {
        self.stream
    }''')

src = src.replace('''                Ok(n) => {
                    got += n;
                    if self.shape.is_some() {
                        self.raw.extend(&buf[..n]);
                    } else {
                        self.input.extend(&buf[..n]);
                    }
                }''', '''                Ok(n) => {
                    got += n;
                    if let Some(tap) = &mut self.tap {
                        if tap.len() < 16384 {
                            tap.extend(&buf[..n]);
                            tap.truncate(16384);
                        }
                    }
                    if self.shape.is_some() {
                        self.raw.extend(&buf[..n]);
                    } else {
                        self.input.extend(&buf[..n]);
                    }
                }''')

open('/mnt/f/Proto/src/stream.rs','w').write(src)
print('stream ok')

# ---- tcpnode ----
src = open('/mnt/f/Proto/src/tcpnode.rs').read()

helper = '''
// Probe relay: a connection that never authenticates is spliced to the cover
// site, so active probes meet a real TLS server. Runs in its own thread; the
// cascade never sees cover traffic.
fn cover_relay(pipe: Pipe, target: &str) {
    let target = target.to_string();
    std::thread::spawn(move || {
        let _ = cover_relay_inner(pipe, target);
    });
}

fn cover_relay_inner(pipe: Pipe, target: String) -> io::Result<()> {
    use std::io::{Read, Write};
    use std::net::ToSocketAddrs;
    let tapped = pipe.take_tap();
    let mut stream = pipe.into_stream();
    stream.set_nonblocking(false)?;
    let addr = target
        .to_socket_addrs()?
        .next()
        .ok_or_else(|| io::Error::other("cover target does not resolve"))?;
    let mut up = TcpStream::connect_timeout(&addr, Duration::from_secs(6))?;
    up.write_all(&tapped)?;
    let mut down_read = up.try_clone()?;
    let mut down_write = stream.try_clone()?;
    let shutdown = stream.try_clone()?;
    std::thread::spawn(move || {
        let _ = io::copy(&mut down_read, &mut down_write);
        let _ = shutdown.shutdown(std::net::Shutdown::Both);
    });
    let _ = io::copy(&mut stream, &mut up);
    Ok(())
}

fn dial_tcp('''

src = src.replace('fn dial_tcp(', helper, 1)

# --- relay: shape+tap accepted pipes; cover on broken/invalid ---
src = src.replace('''                Ok((stream, _)) => {
                    if let Ok(pipe) = Pipe::new(stream) {
                        fresh = Some(pipe);
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => {}
                Err(e) => return Err(e),
            }
        }
        // 2. The fresh connection's first frame must be a valid A1. Noise''', '''                Ok((stream, _)) => {
                    if let Ok(mut pipe) = Pipe::shaped(stream, cfg.shape(true)) {
                        if cfg.cover.is_some() {
                            pipe.enable_tap();
                        }
                        fresh = Some(pipe);
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => {}
                Err(e) => return Err(e),
            }
        }
        // 2. The fresh connection's first frame must be a valid A1. Noise''')

# relay step2: broken pipe path
src = src.replace('''            if broken {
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
                match hello {
                    Some((front_ex, back_ex, b1)) => {
                        if let Some(conn) = fresh.take() {
                            up.pipe = None;
                            stage = Stage::WaitUpstream {
                                conn,
                                front_ex: Box::new(front_ex),
                                back_ex: Box::new(back_ex),
                                b1,
                                since: Instant::now(),
                            };
                        }
                    }
                    None => {
                        fresh = None;
                    }
                }
            }''', '''            if broken {
                match (fresh.take(), &cfg.cover) {
                    (Some(pipe), Some(target)) => cover_relay(pipe, target),
                    _ => {}
                }
            } else if let Some(frame) = frames.into_iter().next() {
                let hello = keys
                    .front
                    .accept(&frame)
                    .and_then(|(front_ex, child)| {
                        keys.back
                            .initiate(&child)
                            .map(|(back_ex, b1)| (front_ex, back_ex, b1))
                    });
                match hello {
                    Some((front_ex, back_ex, b1)) => {
                        if let Some(conn) = fresh.take() {
                            up.pipe = None;
                            stage = Stage::WaitUpstream {
                                conn,
                                front_ex: Box::new(front_ex),
                                back_ex: Box::new(back_ex),
                                b1,
                                since: Instant::now(),
                            };
                        }
                    }
                    None => {
                        match (fresh.take(), &cfg.cover) {
                            (Some(pipe), Some(target)) => cover_relay(pipe, target),
                            _ => {}
                        }
                    }
                }
            }''')

# --- exit: shape+tap accepted pipes ---
src = src.replace('''                Ok((stream, _)) => {
                    if let Ok(pipe) = Pipe::new(stream) {
                        fresh = Some(pipe);
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => {}
                Err(e) => return Err(e),
            }
        }
        // 2. Handshake on the fresh connection.''', '''                Ok((stream, _)) => {
                    if let Ok(mut pipe) = Pipe::shaped(stream, cfg.shape(true)) {
                        if cfg.cover.is_some() {
                            pipe.enable_tap();
                        }
                        fresh = Some(pipe);
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => {}
                Err(e) => return Err(e),
            }
        }
        // 2. Handshake on the fresh connection.''')

# exit step2 broken/invalid paths
src = src.replace('''            if broken {
                fresh = None;
            } else if !frames.is_empty() {
                match handshake_x(&frames, &keys, &mut seen) {
                    Some((conn_front, end, reply)) => {
                        if let Some(mut pipe) = fresh.take() {
                            pipe.queue(&reply, true);
                            let _ = pipe.flush();
                            eprintln!("session established (tcp)");
                            stage = XStage::Active(XLink {
                                end: End {
                                    front: conn_front,
                                    flow: end,
                                    created: Instant::now(),
                                    last_in: Instant::now(),
                                },
                                conn: pipe,
                            });
                        }
                    }
                    None => {
                        fresh = None;
                    }
                }
            }''', '''            if broken {
                match (fresh.take(), &cfg.cover) {
                    (Some(pipe), Some(target)) => cover_relay(pipe, target),
                    _ => {}
                }
            } else if !frames.is_empty() {
                match handshake_x(&frames, &keys, &mut seen) {
                    Some((conn_front, end, reply)) => {
                        if let Some(mut pipe) = fresh.take() {
                            pipe.queue(&reply, true);
                            let _ = pipe.flush();
                            eprintln!("session established (tcp)");
                            stage = XStage::Active(XLink {
                                end: End {
                                    front: conn_front,
                                    flow: end,
                                    created: Instant::now(),
                                    last_in: Instant::now(),
                                },
                                conn: pipe,
                            });
                        }
                    }
                    None => {
                        match (fresh.take(), &cfg.cover) {
                            (Some(pipe), Some(target)) => cover_relay(pipe, target),
                            _ => {}
                        }
                    }
                }
            }''')

open('/mnt/f/Proto/src/tcpnode.rs','w').write(src)
print('tcpnode ok')
