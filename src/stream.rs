use std::collections::VecDeque;
use std::io::{self, Read, Write};
use std::net::TcpStream;
use std::os::fd::{AsRawFd, RawFd};

use crate::shape;
use crate::wire::MAX_WIRE;

// Pause the producer at this watermark. Always finish the current, bounded
// batch: the relay may add padding when it re-encodes each incoming frame.
const READ_BATCH: usize = 32 * 1024;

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
    queue: crate::queue::Queue,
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

// Keep a vendor-specific algorithm if the handset already uses one.
// TCP_CONGESTION is per socket. The kernel rejects unavailable or
// restricted algorithms without changing the existing selection.
#[cfg(any(target_os = "android", test))]
fn replaceable_tcp(name: &[u8]) -> bool {
    matches!(name.split(|b| *b == 0).next(), Some(b"cubic" | b"reno"))
}

fn tcp_algorithm(fd: RawFd) -> Option<[u8; 16]> {
    let mut name = [0u8; 16];
    let mut len = name.len() as libc::socklen_t;
    let rc = unsafe {
        libc::getsockopt(
            fd,
            libc::IPPROTO_TCP,
            libc::TCP_CONGESTION,
            name.as_mut_ptr().cast(),
            &mut len,
        )
    };
    (rc == 0).then_some(name)
}

pub(crate) fn uses_cubic(fd: RawFd) -> bool {
    tcp_algorithm(fd).is_some_and(|name| name.starts_with(b"cubic\0"))
}

#[cfg(any(target_os = "android", test))]
fn android_tcp(fd: RawFd) -> bool {
    if !tcp_algorithm(fd).is_some_and(|name| replaceable_tcp(&name)) {
        return false;
    }
    unsafe {
        libc::setsockopt(
            fd,
            libc::IPPROTO_TCP,
            libc::TCP_CONGESTION,
            c"bbr".as_ptr().cast(),
            4,
        ) == 0
    }
}

// A record in a ring buffer spans at most two contiguous slices. Copy the
// slices in bulk and advance the head once, without walking a Drain bytewise.
fn take_bytes(input: &mut VecDeque<u8>, count: usize, mut append: impl FnMut(&[u8])) {
    let (a, b) = input.as_slices();
    let first = a.len().min(count);
    append(&a[..first]);
    if first < count {
        append(&b[..count - first]);
    }
    drop(input.drain(..count));
}

impl Pipe {
    pub fn shaped(stream: TcpStream, shape: Shape) -> io::Result<Self> {
        stream.set_nonblocking(true)?;
        stream.set_nodelay(true)?;
        // Keepalive, or silently dropped connections (middlebox state expiry)
        // stay zombie-invisible for the whole retransmit timeout.
        let fd = stream.as_raw_fd();
        #[cfg(target_os = "android")]
        if matches!(shape, Shape::Raw | Shape::Tls { server: false, .. }) {
            android_tcp(fd);
        }
        // Per-connection opt-in. Never change host-wide TCP defaults.
        #[cfg(target_os = "linux")]
        if std::env::var("RDPI_TCP_CC").as_deref() == Ok("bbr") {
            let rc = unsafe {
                libc::setsockopt(fd, libc::IPPROTO_TCP, libc::TCP_CONGESTION,
                    c"bbr".as_ptr().cast(), 4)
            };
            if rc != 0 {
                eprintln!("BBR unavailable, keeping system TCP default: {}", io::Error::last_os_error());
            }
        }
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
            queue: crate::queue::Queue::new(fd),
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

    // Bound a stalled established TCP leg without sending extra probes.
    // Leave pre-authentication, cover sockets and OS defaults alone.
    pub(crate) fn bound_stall(&self) {
        let timeout_ms = 20_000i32;
        unsafe {
            libc::setsockopt(
                self.fd(),
                libc::IPPROTO_TCP,
                libc::TCP_USER_TIMEOUT,
                (&timeout_ms as *const i32).cast(),
                std::mem::size_of_val(&timeout_ms) as _,
            );
        }
    }

    pub fn writable(&self) -> bool {
        !self.output.is_empty()
    }

    #[cfg(target_os = "android")]
    pub(crate) fn observe_blocked_write(&mut self) {
        if self.writable() {
            self.queue.observe_blocked(self.stream.as_raw_fd(), std::time::Instant::now());
        }
    }

    pub fn can_queue(&self) -> bool {
        self.output.len() < self.queue.limit()
    }

    pub(crate) fn tun_budget(&self) -> usize {
        if self.queue.can_batch() { 4 } else { 1 }
    }

    pub fn read_budget(&self) -> usize {
        self.queue.limit().saturating_sub(self.output.len()).clamp(MAX_WIRE + 7, READ_BATCH)
    }

    pub fn queue(&mut self, frame: &[u8]) {
        let len = frame.len() as u16;
        // Grow once for the frame, including its existing length fields.
        self.output.reserve(frame.len() + if self.shape.is_some() { 7 } else { 2 });
        if self.shape.is_some() {
            let payload_len = len + 2;
            self.output.extend([0x17, 0x03, 0x03]);
            self.output.extend(payload_len.to_be_bytes());
        }
        self.output.extend(len.to_be_bytes());
        self.output.extend(frame.iter().copied());
    }

    pub fn flush(&mut self) -> io::Result<()> {
        self.queue.refresh(self.stream.as_raw_fd());
        while !self.output.is_empty() {
            let (head, tail) = self.output.as_slices();
            let written = if cfg!(target_os = "android") && !tail.is_empty() {
                // Hand both regions to one socket write, without flattening
                // the ring or waiting for more data. drain handles short I/O.
                self.stream.write_vectored(&[io::IoSlice::new(head), io::IoSlice::new(tail)])
            } else {
                self.stream.write(head)
            };
            match written {
                Ok(0) => return Err(io::Error::new(io::ErrorKind::WriteZero, "pipe closed")),
                Ok(n) => { drop(self.output.drain(..n)); }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => return Ok(()),
                Err(e) if interrupted(&e) => continue,
                Err(e) => return Err(e),
            };
        }
        Ok(())
    }

    // Reads one bounded batch and appends complete frames to `out`.
    // A clean close or any socket error is fatal to the circuit.
    pub fn receive(&mut self, out: &mut Vec<Vec<u8>>) -> io::Result<()> {
        self.receive_batch(out, READ_BATCH)
    }

    pub fn receive_batch(&mut self, out: &mut Vec<Vec<u8>>, budget: usize) -> io::Result<()> {
        let mut buf = [0u8; READ_BATCH];
        let budget = budget.clamp(1, READ_BATCH);
        let mut got = 0usize;
        loop {
            match self.stream.read(&mut buf[got..budget]) {
                Ok(0) if got != 0 => break,
                Ok(0) => {
                    return Err(io::Error::new(io::ErrorKind::UnexpectedEof, "pipe closed"));
                }
                Ok(n) => {
                    if let Some(tap) = &mut self.tap {
                        if tap.len() < 16384 {
                            tap.extend(&buf[got..got + n]);
                            tap.truncate(16384);
                        }
                    }
                    if self.shape.is_some() || self.detect.is_some() {
                        self.raw.extend(&buf[got..got + n]);
                    } else {
                        self.input.extend(&buf[got..got + n]);
                    }
                    got += n;
                    if got == budget {
                        break;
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
                self.input.append(&mut self.raw);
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
            let mut frame = Vec::with_capacity(len);
            take_bytes(&mut self.input, len, |part| frame.extend_from_slice(part));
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
            let header = std::array::from_fn(|i| self.raw[i]);
            let len = shape::valid_record_header(&header)?;
            if self.raw.len() < 5 + len {
                return Ok(());
            }
            drop(self.raw.drain(..5));
            take_bytes(&mut self.raw, len, |part| self.input.extend(part));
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
    fn android_preserves_existing_bbr_and_vendor_algorithms() {
        assert!(replaceable_tcp(b"cubic\0"));
        assert!(replaceable_tcp(b"reno\0\0\0"));
        for name in ["", "bbr", "bbr2", "cubic_custom", "vegas"] {
            assert!(!replaceable_tcp(name.as_bytes()));
        }
        assert!(!android_tcp(-1));
        assert!(!uses_cubic(-1));
    }

    #[test]
    fn android_cc_selection_leaves_connected_socket_usable() {
        let (mut client, mut peer) = pair(Shape::Raw, Shape::Raw);
        // The host may not have BBR or may restrict changing algorithms.
        // Success and refusal must both leave the same TCP connection usable.
        let selected = android_tcp(client.fd());
        if selected {
            assert!(!android_tcp(client.fd()));
        }
        client.queue(b"data");
        assert_eq!(pump(&mut client, &mut peer), [b"data".to_vec()]);
    }

    #[test]
    fn wrapped_record_preserves_the_next_header() {
        let mut ring = VecDeque::with_capacity(8);
        let capacity = ring.capacity();
        ring.resize(capacity - 1, 0);
        drop(ring.drain(..capacity - 2));
        ring.extend([1, 2, 3, 0, 7]);
        assert!(!ring.as_slices().1.is_empty());
        let mut data = Vec::new();
        take_bytes(&mut ring, 4, |part| data.extend_from_slice(part));
        assert_eq!(data, [0, 1, 2, 3]);
        assert_eq!(ring, [0, 7]);
    }

    #[test]
    fn blocked_writer_preserves_the_last_batch_and_resumes() {
        let (mut a, mut b) = pair(Shape::Raw, Shape::Raw);
        let mut frames = Vec::new();
        while a.can_queue() {
            frames.push(vec![frames.len() as u8; MAX_WIRE]);
            a.queue(frames.last().unwrap());
        }
        // These frames were already read before crossing the watermark.
        for _ in 0..160 {
            frames.push(vec![frames.len() as u8; MAX_WIRE]);
            a.queue(frames.last().unwrap());
        }
        assert!(!a.can_queue());
        let mut got = Vec::new();
        for _ in 0..100 {
            a.flush().unwrap();
            b.receive(&mut got).unwrap();
            if got.len() == frames.len() { break; }
            std::thread::sleep(std::time::Duration::from_millis(5));
        }
        assert!(a.can_queue());
        assert_eq!(got, frames);
    }

    #[test]
    fn shaped_roundtrip() {
        let (mut c, mut s) = pair(
            Shape::Tls { sni: "www.microsoft.com".into(), server: false },
            Shape::Tls { sni: "www.microsoft.com".into(), server: true },
        );
        c.queue(b"hello-frame");
        let got = pump(&mut c, &mut s);
        assert_eq!(got, vec![b"hello-frame".to_vec()]);

        s.queue(b"reply-frame");
        let got = pump(&mut s, &mut c);
        assert_eq!(got, vec![b"reply-frame".to_vec()]);
    }

    #[test]
    fn detect_accepts_tls_client() {
        let (mut c, mut s) = pair(
            Shape::Tls { sni: "example.com".into(), server: false },
            Shape::Detect { sni: "example.com".into() },
        );
        c.queue(b"shaped-frame");
        let got = pump(&mut c, &mut s);
        assert_eq!(got, vec![b"shaped-frame".to_vec()]);
        s.queue(b"shaped-reply");
        let got = pump(&mut s, &mut c);
        assert_eq!(got, vec![b"shaped-reply".to_vec()]);
    }

    #[test]
    fn detect_accepts_raw_client() {
        let (mut c, mut s) = pair(Shape::Raw, Shape::Detect { sni: "example.com".into() });
        c.queue(b"raw-frame");
        let got = pump(&mut c, &mut s);
        assert_eq!(got, vec![b"raw-frame".to_vec()]);
        s.queue(b"raw-reply");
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
        c.queue(b"x");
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
