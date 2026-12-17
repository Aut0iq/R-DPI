use std::collections::VecDeque;
use std::io::{self, Read, Write};
use std::net::TcpStream;
use std::os::fd::{AsRawFd, RawFd};

use crate::shape;
use crate::wire::MAX_WIRE;

// Pending outbound bytes above this cap make the pipe drop new data frames.
// Handshake-sized control frames are queued regardless; the cap exists so a
// slow link turns excess into loss instead of unbounded queueing delay.
pub const CAP: usize = 256 * 1024;

#[derive(Clone)]
pub enum Shape {
    Raw,
    // TLS 1.3 outer shape; server side answers the fake hello only after the
    // first client bytes arrive, like a real TLS server would.
    Tls { sni: String, server: bool },
    // Server-side autodetect: TLS records start 16 03, noise frames start
    // with a big-endian length whose first byte is 0x00. Decided once on the
    // first bytes, then behaves as the detected shape for the connection.
    Detect { sni: String },
}

pub struct Pipe {
    stream: TcpStream,
    input: VecDeque<u8>,
    output: VecDeque<u8>,
    raw: VecDeque<u8>,
    shape: Option<(String, bool)>,
    skip: usize,
    hello_pending: bool,
    tap: Option<Vec<u8>>,
    detect: Option<String>,
}

fn interrupted(error: &io::Error) -> bool {
    error.kind() == io::ErrorKind::Interrupted
}

impl Pipe {
    pub fn new(stream: TcpStream) -> io::Result<Self> {
        Self::shaped(stream, Shape::Raw)
    }

    pub fn shaped(stream: TcpStream, shape: Shape) -> io::Result<Self> {
        stream.set_nonblocking(true)?;
        stream.set_nodelay(true)?;
        // Keepalive, or silently dropped connections (middlebox state expiry)
        // stay zombie-invisible for the whole retransmit timeout.
        let fd = stream.as_raw_fd();
        for (opt, val) in [
            (libc::TCP_KEEPIDLE, 30i32),
            (libc::TCP_KEEPINTVL, 10),
            (libc::TCP_KEEPCNT, 3),
        ] {
            unsafe {
                libc::setsockopt(
                    fd,
                    libc::IPPROTO_TCP,
                    opt,
                    &val as *const i32 as _,
                    std::mem::size_of::<i32>() as _,
                )
            };
        }
        unsafe {
            libc::setsockopt(
                fd,
                libc::SOL_SOCKET,
                libc::SO_KEEPALIVE,
                &1i32 as *const i32 as _,
                std::mem::size_of::<i32>() as _,
            )
        };
        let mut pipe = Self {
            stream,
            input: VecDeque::new(),
            output: VecDeque::new(),
            raw: VecDeque::new(),
            shape: None,
            skip: 0,
            hello_pending: false,
            tap: None,
            detect: None,
        };
        if let Shape::Detect { sni } = shape.clone() {
            pipe.detect = Some(sni);
        }
        if let Shape::Tls { sni, server } = shape {
            if server {
                pipe.skip = shape::CLIENT_HELLO_LEN;
                pipe.hello_pending = true;
            } else {
                pipe.skip = shape::SERVER_HELLO_LEN;
                let hello = shape::client_hello(&sni);
                pipe.output.extend(hello);
            }
            pipe.shape = Some((sni, server));
        }
        Ok(pipe)
    }

    pub fn fd(&self) -> RawFd {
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
    }

    pub fn writable(&self) -> bool {
        !self.output.is_empty()
    }

    // Returns false when the frame was dropped because the queue is full.
    pub fn queue(&mut self, frame: &[u8], force: bool) -> bool {
        let len = frame.len() as u16;
        let wrapped = if self.shape.is_some() { 5 } else { 0 };
        if !force && self.output.len() + frame.len() + 2 + wrapped > CAP {
            return false;
        }
        if self.shape.is_some() {
            let payload_len = len + 2;
            self.output.extend([0x17, 0x03, 0x03]);
            self.output.extend(payload_len.to_be_bytes());
        }
        self.output.extend(len.to_be_bytes());
        self.output.extend(frame.iter().copied());
        true
    }

    pub fn flush(&mut self) -> io::Result<()> {
        while !self.output.is_empty() {
            let contiguous = self.output.as_slices().0;
            match self.stream.write(contiguous) {
                Ok(0) => return Err(io::Error::new(io::ErrorKind::WriteZero, "pipe closed")),
                Ok(n) => { drop(self.output.drain(..n)); }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => return Ok(()),
                Err(e) if interrupted(&e) => continue,
                Err(e) => return Err(e),
            };
        }
        Ok(())
    }

    // Reads everything the kernel has and appends complete frames to `out`.
    // A clean close or any socket error is fatal to the circuit.
    pub fn receive(&mut self, out: &mut Vec<Vec<u8>>) -> io::Result<()> {
        let mut buf = [0u8; 64 * 1024];
        let mut got = 0usize;
        loop {
            match self.stream.read(&mut buf) {
                Ok(0) => {
                    return Err(io::Error::new(io::ErrorKind::UnexpectedEof, "pipe closed"));
                }
                Ok(n) => {
                    got += n;
                    if let Some(tap) = &mut self.tap {
                        if tap.len() < 16384 {
                            tap.extend(&buf[..n]);
                            tap.truncate(16384);
                        }
                    }
                    if self.shape.is_some() || self.detect.is_some() {
                        self.raw.extend(&buf[..n]);
                    } else {
                        self.input.extend(&buf[..n]);
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(e) if interrupted(&e) => continue,
                Err(e) => return Err(e),
            }
        }
        if self.detect.is_some() && self.raw.len() >= 2 {
            let sni = self.detect.take().unwrap();
            if self.raw[0] == 0x16 && self.raw[1] == 0x03 {
                self.shape = Some((sni, true));
                self.skip = shape::CLIENT_HELLO_LEN;
                self.hello_pending = true;
            } else {
                let rest: Vec<u8> = self.raw.drain(..).collect();
                self.input.extend(rest);
            }
        }
        if self.shape.is_some() {
            // a real TLS server answers only after the client speaks first
            if self.hello_pending && got > 0 {
                self.hello_pending = false;
                let hello = shape::server_hello();
                let mut merged: VecDeque<u8> = hello.into_iter().collect();
                merged.append(&mut self.output);
                self.output = merged;
            }
            self.deframe()?;
        }
        loop {
            if self.input.len() < 2 {
                break;
            }
            let len = u16::from_be_bytes([self.input[0], self.input[1]]) as usize;
            if len > MAX_WIRE + 64 {
                return Err(io::Error::other("oversized frame in stream"));
            }
            if self.input.len() < 2 + len {
                break;
            }
            drop(self.input.drain(..2));
            let frame: Vec<u8> = self.input.drain(..len).collect();
            out.push(frame);
        }
        Ok(())
    }

    // Moves raw wire bytes through the fake-hello skip and the TLS record
    // layer into the frame buffer.
    fn deframe(&mut self) -> io::Result<()> {
        if self.skip > 0 {
            let n = self.skip.min(self.raw.len());
            drop(self.raw.drain(..n));
            self.skip -= n;
            if self.skip > 0 {
                return Ok(());
            }
        }
        loop {
            if self.raw.len() < 5 {
                return Ok(());
            }
            let header: [u8; 5] = self.raw.iter().take(5).copied().collect::<Vec<u8>>().try_into().map_err(|_| io::Error::other("short header"))?;
            let len = shape::valid_record_header(&header)?;
            if self.raw.len() < 5 + len {
                return Ok(());
            }
            drop(self.raw.drain(..5));
            let payload: Vec<u8> = self.raw.drain(..len).collect();
            self.input.extend(payload);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    fn pair(shape_c: Shape, shape_s: Shape) -> (Pipe, Pipe) {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        let client = TcpStream::connect(addr).unwrap();
        let (server, _) = listener.accept().unwrap();
        (
            Pipe::shaped(client, shape_c).unwrap(),
            Pipe::shaped(server, shape_s).unwrap(),
        )
    }

    fn pump(a: &mut Pipe, b: &mut Pipe) -> Vec<Vec<u8>> {
        a.flush().unwrap();
        std::thread::sleep(std::time::Duration::from_millis(50));
        let mut out = Vec::new();
        b.receive(&mut out).unwrap();
        out
    }

    #[test]
    fn shaped_roundtrip() {
        let (mut c, mut s) = pair(
            Shape::Tls { sni: "www.microsoft.com".into(), server: false },
            Shape::Tls { sni: "www.microsoft.com".into(), server: true },
        );
        c.queue(b"hello-frame", true);
        let got = pump(&mut c, &mut s);
        assert_eq!(got, vec![b"hello-frame".to_vec()]);

        s.queue(b"reply-frame", true);
        let got = pump(&mut s, &mut c);
        assert_eq!(got, vec![b"reply-frame".to_vec()]);
    }

    #[test]
    fn detect_accepts_tls_client() {
        let (mut c, mut s) = pair(
            Shape::Tls { sni: "example.com".into(), server: false },
            Shape::Detect { sni: "example.com".into() },
        );
        c.queue(b"shaped-frame", true);
        let got = pump(&mut c, &mut s);
        assert_eq!(got, vec![b"shaped-frame".to_vec()]);
        s.queue(b"shaped-reply", true);
        let got = pump(&mut s, &mut c);
        assert_eq!(got, vec![b"shaped-reply".to_vec()]);
    }

    #[test]
    fn detect_accepts_raw_client() {
        let (mut c, mut s) = pair(Shape::Raw, Shape::Detect { sni: "example.com".into() });
        c.queue(b"raw-frame", true);
        let got = pump(&mut c, &mut s);
        assert_eq!(got, vec![b"raw-frame".to_vec()]);
        s.queue(b"raw-reply", true);
        let got = pump(&mut s, &mut c);
        assert_eq!(got, vec![b"raw-reply".to_vec()]);
    }

    #[test]
    fn shaped_stream_looks_like_tls() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        let client = TcpStream::connect(addr).unwrap();
        let (mut server, _) = listener.accept().unwrap();
        let mut c = Pipe::shaped(
            client,
            Shape::Tls { sni: "example.com".into(), server: false },
        )
        .unwrap();
        c.queue(b"x", true);
        c.flush().unwrap();
        std::thread::sleep(std::time::Duration::from_millis(50));
        server.set_nonblocking(false).unwrap();
        let mut buf = [0u8; 9];
        use std::io::Read;
        server.read_exact(&mut buf).unwrap();
        assert_eq!(buf[0], 0x16); // handshake record first
        assert_eq!(&buf[1..3], &[0x03, 0x01]);
    }
}
