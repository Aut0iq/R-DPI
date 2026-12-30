use std::collections::VecDeque;
use std::io;
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::os::fd::{AsRawFd, RawFd};
use std::time::{Duration, Instant};

use sha2::{Digest, Sha256};

use crate::session::{CLOCK_SKEW, Exchange, Keys};
use crate::stream::{Pipe, Shape};
use crate::transport::Transport;
use crate::tun::Tun;
use crate::wire::{Channel, Kind};

const IDLE: Duration = Duration::from_secs(75);
// An unanswered handshake means the upstream is a zombie: the round trip to
// X costs milliseconds, and client retries otherwise refresh this stage
// forever while reusing the dead pipe.
const PENDING: Duration = Duration::from_secs(5);
const TICK: Duration = Duration::from_millis(250);
const LIFETIME_CLIENT: Duration = Duration::from_secs(3300);
const LIFETIME_SERVER: Duration = Duration::from_secs(3600);

fn timeout() -> io::Error {
    io::Error::new(io::ErrorKind::TimedOut, "handshake timed out")
}

// Poll indices are positional per call site; revents of fd -1 are always zero.
fn pollfd(fd: RawFd, write: bool) -> libc::pollfd {
    libc::pollfd {
        fd,
        events: libc::POLLIN | if write { libc::POLLOUT } else { 0 },
        revents: 0,
    }
}

fn wait(fds: &mut [libc::pollfd], delay: Duration) -> io::Result<()> {
    for fd in fds.iter_mut() {
        fd.revents = 0;
    }
    let timeout = libc::timespec {
        tv_sec: 0,
        tv_nsec: delay.min(TICK).as_nanos() as _,
    };
    let n = unsafe { libc::ppoll(fds.as_mut_ptr(), fds.len() as _, &timeout, std::ptr::null()) };
    if n < 0 {
        let error = io::Error::last_os_error();
        if error.kind() == io::ErrorKind::Interrupted {
            return Ok(());
        }
        return Err(error);
    }
    Ok(())
}

fn seal(pipe: &mut Pipe, channel: &mut Channel, body: &[u8]) {
    if let Some(frame) = channel.seal(Kind::Relay, body) {
        pipe.queue(&frame);
    }
}

// ---------------------------------------------------------------- client

struct End {
    front: Channel,
    flow: Transport,
    created: Instant,
    last_in: Instant,
}

impl End {
    fn new(front: Channel, back: Channel, client: bool) -> Self {
        let now = Instant::now();
        Self {
            front,
            flow: Transport::new(back, client, false),
            created: now,
            last_in: now,
        }
    }

    fn expired(&self, client: bool) -> bool {
        let lifetime = if client {
            LIFETIME_CLIENT
        } else {
            LIFETIME_SERVER
        };
        self.created.elapsed() >= lifetime
            || self.last_in.elapsed() >= IDLE
            || self.front.next_pn() >= (1 << 32) - 1
            || self.flow.failed
    }

    // A frame arrived from the wire; returns false when it did not belong to us.
    fn inbound(&mut self, tun: &Tun, client: bool, data: &[u8]) -> io::Result<bool> {
        let Some(outer) = self.front.open(data) else {
            return Ok(false);
        };
        if outer.kind != Kind::Relay {
            return Ok(false);
        }
        let ok = self.flow.receive(&outer.body, Instant::now(), |p| {
            crate::tun::clamp_mss(p, tun.mtu);
            tun.deliver(p, !client)
        })?;
        if ok {
            self.last_in = Instant::now();
        }
        Ok(ok)
    }

    // A single poll can service several packets already waiting in TUN.
    // Never wait to fill the batch or take another packet after backpressure.
    fn forward_tun(
        &mut self,
        tun: &Tun,
        client: bool,
        budget: usize,
        pipe: &mut Pipe,
    ) -> io::Result<()> {
        let budget = if tun.nonblocking { budget } else { 1 };
        for _ in 0..budget {
            let now = Instant::now();
            if !pipe.can_queue() || !self.flow.can_read(now) {
                break;
            }
            let Some(ip) = tun.read(client)? else { break };
            if let Some(inner) = self.flow.ip(ip, now) {
                self.send_inner(pipe, &inner);
            }
        }
        Ok(())
    }

    fn send_inner(&mut self, pipe: &mut Pipe, inner: &[u8]) {
        seal(pipe, &mut self.front, inner);
    }
}

#[derive(Clone, Default)]
pub struct TcpCfg {
    // TLS 1.3 outer shape with this cover SNI when set.
    pub tls: Option<String>,
    // Probe relay target host:port for connections that never authenticate.
    pub cover: Option<String>,
}

impl TcpCfg {
    pub fn shape(&self, server: bool) -> Shape {
        match (&self.tls, server) {
            (Some(sni), true) => Shape::Detect { sni: sni.clone() },
            (Some(sni), false) => Shape::Tls {
                sni: sni.clone(),
                server,
            },
            (None, _) => Shape::Raw,
        }
    }
}

// Probe relay: a connection that never authenticates is spliced to the cover
// site, so active probes meet a real TLS server. Runs in its own thread; the
// cascade never sees cover traffic.
fn cover_relay(pipe: Pipe, target: &str) {
    let target = target.to_string();
    std::thread::spawn(move || {
        let _ = cover_relay_inner(pipe, target);
    });
}

fn cover_relay_inner(mut pipe: Pipe, target: String) -> io::Result<()> {
    use std::io::Write;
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

// Fresh connections get this long to produce a valid hello; a browser or
// scanner that never does gets relayed to the cover or dropped.
const FRESH_TTL: Duration = Duration::from_secs(5);

fn dial_tcp(pipe: &mut Pipe, keys: &Keys, cancel: Option<RawFd>) -> io::Result<Option<End>> {
    let (mut e, e1) = keys
        .back
        .initiate(&[])
        .ok_or_else(|| io::Error::other("E init failed"))?;
    let (mut a, a1) = keys
        .front
        .initiate(&e1)
        .ok_or_else(|| io::Error::other("A init failed"))?;
    pipe.queue(&a1);
    pipe.flush()?;
    let deadline = Instant::now() + Duration::from_secs(8);
    while Instant::now() < deadline {
        let mut fds = [
            pollfd(pipe.fd(), pipe.writable()),
            pollfd(cancel.unwrap_or(-1), false),
        ];
        wait(&mut fds, deadline.saturating_duration_since(Instant::now()))?;
        if fds[1].revents != 0 {
            return Err(io::Error::new(io::ErrorKind::Interrupted, "client stopped"));
        }
        if fds[0].revents & libc::POLLOUT != 0 {
            pipe.flush()?;
        }
        if fds[0].revents & (libc::POLLIN | libc::POLLHUP | libc::POLLERR) == 0 {
            continue;
        }
        let mut frames = Vec::new();
        pipe.receive(&mut frames)?;
        for frame in frames {
            let Some((front, e2)) = keys.front.finish(&mut a, &frame) else {
                continue;
            };
            let Some((back, _)) = keys.back.finish(&mut e, &e2) else {
                return Ok(None);
            };
            return Ok(Some(End::new(front, back, true)));
        }
    }
    Ok(None)
}

pub struct StreamClient {
    keys: Keys,
    cfg: TcpCfg,
}

impl StreamClient {
    pub fn new(keys: Keys, cfg: TcpCfg) -> Self {
        Self { keys, cfg }
    }

    // One TCP connection lifecycle: dial, then forward until loss or expiry.
    // The cancel fd interrupting the loop is how Android stops the tunnel.
    pub fn run_once(
        &self,
        stream: TcpStream,
        tun: &Tun,
        cancel: Option<RawFd>,
        ready: impl FnOnce(),
    ) -> io::Result<()> {
        let mut pipe = Pipe::shaped(stream, self.cfg.shape(false))?;
        let Some(mut end) = dial_tcp(&mut pipe, &self.keys, cancel)? else {
            return Err(timeout());
        };
        let mut notify = Some(ready);
        let mut upload = (cfg!(target_os = "android") && tun.nonblocking)
            .then(crate::upload::Upload::default);
        let mut frames = Vec::new();
        loop {
            if end.expired(true) {
                return Ok(());
            }
            let now = Instant::now();
            if let Some(msg) = end.flow.tick(now) {
                end.send_inner(&mut pipe, &msg);
            }
            if end.flow.ready {
                if let Some(f) = notify.take() {
                    pipe.bound_stall();
                    f();
                }
            }
            let mut local_work = false;
            if let Some(q) = upload.as_mut() {
                // Give socket reads and cancellation a turn even if a large
                // number of small packets fit into the stream buffer at once.
                for _ in 0..crate::upload::READ_BATCH {
                    if q.is_empty() || !pipe.can_queue() || !end.flow.can_read(now) {
                        break;
                    }
                    let Some(ip) = q.pop() else { break };
                    if let Some(inner) = end.flow.ip(ip, now) {
                        end.send_inner(&mut pipe, &inner);
                    }
                }
                local_work = !q.is_empty() && pipe.can_queue() && end.flow.can_read(now);
            }
            // A full Android queue blocks only TUN reads. The socket remains
            // polled for reads and writes, and cancel always stays armed.
            let room = upload.as_ref().map_or_else(|| pipe.can_queue(), crate::upload::Upload::has_room);
            let can_read = room && end.flow.can_read(now);
            let mut fds = [
                pollfd(pipe.fd(), pipe.writable()),
                pollfd(if can_read { tun.fd() } else { -1 }, false),
                pollfd(cancel.unwrap_or(-1), false),
            ];
            // A partial drain must not sleep until another fd becomes ready.
            // As soon as either limit blocks, resume normal blocking poll.
            let delay = if local_work { Duration::ZERO } else { end.flow.wait(now) };
            wait(&mut fds, delay)?;
            if fds[2].revents != 0 {
                return Err(io::Error::new(io::ErrorKind::Interrupted, "client stopped"));
            }
            #[cfg(target_os = "android")]
            if fds[0].revents & libc::POLLOUT == 0 {
                // Reuse a wakeup the client already needed. No new timer.
                pipe.observe_blocked_write();
            }
            if fds[0].revents & libc::POLLOUT != 0 {
                pipe.flush()?;
            }
            if fds[0].revents & (libc::POLLIN | libc::POLLHUP | libc::POLLERR) != 0 {
                pipe.receive(&mut frames)?;
                for frame in frames.drain(..) {
                    end.inbound(tun, true, &frame)?;
                }
            }
            if fds[1].revents & libc::POLLIN != 0 {
                if let Some(q) = upload.as_mut().filter(|q| !q.is_empty() || !pipe.can_queue()) {
                    if end.flow.can_read(Instant::now()) {
                        q.fill(|| tun.read(true))?;
                    }
                } else {
                    end.forward_tun(tun, true, pipe.tun_budget(), &mut pipe)?;
                }
            }
        }
    }
}

fn retry_connection(kind: io::ErrorKind) -> bool {
    use io::ErrorKind::*;
    matches!(
        kind,
        TimedOut | ConnectionAborted | ConnectionReset | ConnectionRefused | UnexpectedEof
            | NetworkDown | NetworkUnreachable | HostUnreachable | BrokenPipe | NotConnected
            | Interrupted
    )
}

pub fn client(remote: SocketAddr, tun: Tun, keys: Keys, cfg: TcpCfg) -> io::Result<()> {
    let client = StreamClient::new(keys, cfg);
    loop {
        let result =
            TcpStream::connect_timeout(&remote, Duration::from_secs(8)).and_then(|stream| {
                client.run_once(stream, &tun, None, || {
                    eprintln!("C: end-to-end session ready")
                })
            });
        if let Err(e) = result {
            if !retry_connection(e.kind()) {
                return Err(e);
            }
        }
        eprintln!("C: session ended; reconnecting");
        std::thread::sleep(Duration::from_secs(1));
    }
}

// ---------------------------------------------------------------- relay

// The listener can own a fresh socket, one authenticated candidate and one
// active session. Poll results are always consumed before replacing a socket.
type Fresh = Option<(Pipe, Instant)>;

fn interest(pipe: &Pipe) -> libc::pollfd {
    pollfd(pipe.fd(), pipe.writable())
}

fn readable(events: i16) -> bool {
    events & (libc::POLLIN | libc::POLLHUP | libc::POLLERR) != 0
}

fn cover(pipe: Pipe, cfg: &TcpCfg) {
    if let Some(target) = &cfg.cover {
        cover_relay(pipe, target);
    }
}

fn accept_fresh(listener: &TcpListener, fresh: &mut Fresh, cfg: &TcpCfg) -> io::Result<()> {
    match listener.accept() {
        Ok((stream, _)) => {
            if let Ok(mut pipe) = Pipe::shaped(stream, cfg.shape(true)) {
                if cfg.cover.is_some() {
                    pipe.enable_tap();
                }
                *fresh = Some((pipe, Instant::now()));
            }
        }
        // A peer can disappear between poll and accept. Keep the active link.
        Err(e) if matches!(
            e.kind(),
            io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted | io::ErrorKind::ConnectionAborted
        ) => {}
        Err(e) => return Err(e),
    }
    Ok(())
}

fn first_frame(fresh: &mut Fresh, events: i16, cfg: &TcpCfg) -> Option<(Pipe, Vec<u8>)> {
    let (pipe, since) = fresh.as_mut()?;
    let mut frames = Vec::new();
    if since.elapsed() >= FRESH_TTL
        || (events & libc::POLLOUT != 0 && pipe.flush().is_err())
        || (readable(events) && pipe.receive(&mut frames).is_err())
    {
        cover(fresh.take()?.0, cfg);
        return None;
    }
    let frame = frames.into_iter().next()?;
    Some((fresh.take()?.0, frame))
}

#[derive(Default)]
struct Recent(VecDeque<(Instant, [u8; 32])>);

impl Recent {
    fn remember(&mut self, data: &[u8], now: Instant) -> bool {
        while self
            .0
            .front()
            .is_some_and(|(at, _)| now.duration_since(*at).as_secs() > CLOCK_SKEW * 2)
        {
            self.0.pop_front();
        }
        let hash: [u8; 32] = Sha256::digest(data).into();
        if self.0.len() >= 256 || self.0.iter().any(|(_, old)| *old == hash) {
            return false;
        }
        self.0.push_back((now, hash));
        true
    }
}

struct Link {
    client: Pipe,
    exit: Pipe,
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
            || self.back.next_pn() >= (1 << 32) - 1
    }

    fn interests(&self) -> [libc::pollfd; 2] {
        let mut fds = [interest(&self.client), interest(&self.exit)];
        if !self.exit.can_queue() {
            fds[0].events &= !libc::POLLIN;
        }
        if !self.client.can_queue() {
            fds[1].events &= !libc::POLLIN;
        }
        fds
    }

    // Only the authenticated outer envelope is interpreted here.
    fn forward(
        src: &mut Pipe,
        rx: &mut Channel,
        dst: &mut Pipe,
        tx: &mut Channel,
        events: i16,
    ) -> io::Result<bool> {
        if !readable(events) {
            return Ok(false);
        }
        if !dst.can_queue() {
            if events & (libc::POLLHUP | libc::POLLERR) != 0 {
                return Err(io::ErrorKind::BrokenPipe.into());
            }
            return Ok(false);
        }
        let mut frames = Vec::new();
        src.receive_batch(&mut frames, dst.read_budget())?;
        let mut relayed = false;
        for data in frames {
            if let Some(frame) = rx.open(&data) {
                if frame.kind == Kind::Relay {
                    seal(dst, tx, &frame.body);
                    relayed = true;
                }
            }
        }
        if relayed {
            dst.flush()?;
        }
        Ok(relayed)
    }

    fn pump(&mut self, fds: &[libc::pollfd]) -> io::Result<(bool, bool)> {
        if fds[0].revents & libc::POLLOUT != 0 {
            self.client.flush()?;
        }
        if fds[1].revents & libc::POLLOUT != 0 {
            self.exit.flush()?;
        }
        let to_x = Self::forward(
            &mut self.client,
            &mut self.front,
            &mut self.exit,
            &mut self.back,
            fds[0].revents,
        )?;
        let to_c = Self::forward(
            &mut self.exit,
            &mut self.back,
            &mut self.client,
            &mut self.front,
            fds[1].revents,
        )?;
        if to_c || to_x {
            self.last_in = Instant::now();
        }
        Ok((to_x, to_c))
    }
}

// Dial and prove a new connection outside the active link's poll loop. A failed
// dial, late B2, failed READY or disconnected client only drops the candidate.
fn candidate(
    mut client: Pipe,
    keys: &Keys,
    front_ex: Exchange,
    child: Vec<u8>,
    exit: SocketAddr,
    shape: Shape,
) -> Option<Link> {
    let deadline = Instant::now() + PENDING;
    let (mut back_ex, b1) = keys.back.initiate(&child)?;
    let sock = TcpStream::connect_timeout(&exit, Duration::from_secs(3)).ok()?;
    let mut upstream = Pipe::shaped(sock, shape).ok()?;
    upstream.queue(&b1);
    upstream.flush().ok()?;
    let reply = loop {
        if Instant::now() >= deadline {
            return None;
        }
        let mut fds = [interest(&client), interest(&upstream)];
        wait(&mut fds, deadline.saturating_duration_since(Instant::now())).ok()?;
        if readable(fds[0].revents) {
            return None;
        }
        if fds[0].revents & libc::POLLOUT != 0 {
            client.flush().ok()?;
        }
        if fds[1].revents & libc::POLLOUT != 0 {
            upstream.flush().ok()?;
        }
        if readable(fds[1].revents) {
            let mut frames = Vec::new();
            upstream.receive(&mut frames).ok()?;
            if let Some(frame) = frames.into_iter().next() {
                break frame;
            }
        }
    };
    let (back, e2) = keys.back.finish(&mut back_ex, &reply)?;
    let (front, a2) = keys.front.answer(front_ex, &e2)?;
    client.queue(&a2);
    client.flush().ok()?;
    let created = Instant::now();
    let mut link = Link {
        client,
        exit: upstream,
        front,
        back,
        created,
        last_in: created,
    };
    // X sends no RELAY until it authenticates READY. R can verify that the
    // return path worked without ever looking at the E payload.
    let mut outbound = false;
    while created.elapsed() < PENDING {
        let mut fds = link.interests();
        wait(&mut fds, PENDING.saturating_sub(created.elapsed())).ok()?;
        let (sent, received) = link.pump(&fds).ok()?;
        if received {
            return outbound.then_some(link);
        }
        outbound |= sent;
    }
    None
}

struct Pending {
    signal: std::os::unix::net::UnixStream,
    worker: std::thread::JoinHandle<Option<Link>>,
}

pub fn relay(bind: SocketAddr, exit: SocketAddr, keys: Keys, cfg: TcpCfg) -> io::Result<()> {
    let listener = TcpListener::bind(bind)?;
    listener.set_nonblocking(true)?;
    eprintln!("listening on {bind} (tcp)");
    let keys = std::sync::Arc::new(keys);
    let mut active: Option<Link> = None;
    let mut pending: Option<Pending> = None;
    let mut fresh: Fresh = None;
    let mut seen = Recent::default();
    loop {
        if active.as_ref().is_some_and(Link::expired) {
            active = None;
        }
        let [c, x] = active
            .as_ref()
            .map(Link::interests)
            .unwrap_or([pollfd(-1, false); 2]);
        let mut fds = [
            pollfd(listener.as_raw_fd(), false),
            c,
            x,
            fresh
                .as_ref()
                .map(|(p, _)| interest(p))
                .unwrap_or(pollfd(-1, false)),
            pollfd(pending.as_ref().map_or(-1, |p| p.signal.as_raw_fd()), false),
        ];
        wait(&mut fds, TICK)?;
        if let Some(link) = active.as_mut() {
            if link.pump(&fds[1..3]).is_err() {
                active = None;
            }
        }
        if readable(fds[4].revents) {
            if let Some(done) = pending.take() {
                if let Ok(Some(link)) = done.worker.join() {
                    link.client.bound_stall();
                    link.exit.bound_stall();
                    active = Some(link);
                    eprintln!("session established (tcp)");
                }
            }
        }
        if let Some((mut conn, frame)) = first_frame(&mut fresh, fds[3].revents, &cfg) {
            if let Some((front, child)) = keys.front.accept(&frame) {
                if pending.is_none() && seen.remember(&frame, Instant::now()) {
                    drop(conn.take_tap());
                    let keys = keys.clone();
                    let shape = cfg.shape(false);
                    if let Ok((signal, notify)) = std::os::unix::net::UnixStream::pair() {
                        let worker = std::thread::Builder::new().spawn(move || {
                            let link = candidate(conn, &keys, front, child, exit, shape);
                            drop(notify);
                            link
                        });
                        if let Ok(worker) = worker {
                            pending = Some(Pending { signal, worker });
                        }
                    }
                }
            } else {
                cover(conn, &cfg);
            }
        }
        if fds[0].revents & libc::POLLIN != 0 {
            accept_fresh(&listener, &mut fresh, &cfg)?;
        }
    }
}

// ---------------------------------------------------------------- exit

struct XLink {
    conn: Pipe,
    end: End,
}

impl XLink {
    fn pump(&mut self, tun: &Tun, events: i16, tun_readable: bool) -> io::Result<()> {
        if events & libc::POLLOUT != 0 {
            self.conn.flush()?;
        }
        if readable(events) {
            let mut frames = Vec::new();
            self.conn.receive(&mut frames)?;
            for frame in frames {
                self.end.inbound(tun, false, &frame)?;
            }
        }
        if tun_readable {
            self.end.forward_tun(tun, false, self.conn.tun_budget(), &mut self.conn)?;
        }
        let now = Instant::now();
        if let Some(msg) = self.end.flow.tick(now) {
            self.end.send_inner(&mut self.conn, &msg);
        }
        if self.conn.writable() {
            self.conn.flush()?;
        }
        Ok(())
    }
}

pub fn exit(bind: SocketAddr, tun: Tun, keys: Keys, cfg: TcpCfg) -> io::Result<()> {
    let listener = TcpListener::bind(bind)?;
    listener.set_nonblocking(true)?;
    eprintln!("listening on {bind} (tcp)");
    let mut active: Option<XLink> = None;
    let mut pending: Option<XLink> = None;
    let mut fresh: Fresh = None;
    let mut seen = Recent::default();
    loop {
        if active.as_ref().is_some_and(|l| l.end.expired(false)) {
            active = None;
        }
        if pending
            .as_ref()
            .is_some_and(|l| l.end.created.elapsed() >= PENDING)
        {
            pending = None;
        }
        let now = Instant::now();
        let read_tun = active
            .as_ref()
            .is_some_and(|l| l.conn.can_queue() && l.end.flow.can_read(now));
        let delay = active.as_ref().map_or(TICK, |l| l.end.flow.wait(now));
        let mut fds = [
            pollfd(listener.as_raw_fd(), false),
            active
                .as_ref()
                .map_or(pollfd(-1, false), |l| interest(&l.conn)),
            pollfd(if read_tun { tun.fd() } else { -1 }, false),
            fresh
                .as_ref()
                .map_or(pollfd(-1, false), |(p, _)| interest(p)),
            pending
                .as_ref()
                .map_or(pollfd(-1, false), |l| interest(&l.conn)),
        ];
        wait(&mut fds, delay)?;
        if let Some(link) = active.as_mut() {
            if link
                .pump(&tun, fds[1].revents, fds[2].revents & libc::POLLIN != 0)
                .is_err()
            {
                active = None;
            }
        }
        if let Some(link) = pending.as_mut() {
            // The candidate never reads TUN. Only an authenticated E READY
            // sets ready on a server Transport, which queues its ACK here.
            if link.pump(&tun, fds[4].revents, false).is_err() {
                pending = None;
            } else if link.end.flow.ready {
                link.conn.bound_stall();
                active = pending.take();
                eprintln!("session established (tcp)");
            }
        }
        if let Some((mut conn, frame)) = first_frame(&mut fresh, fds[3].revents, &cfg) {
            if let Some((front_ex, child)) = keys.front.accept(&frame) {
                if pending.is_some() {
                    continue;
                }
                let Some((end_ex, _)) = keys.back.accept(&child) else {
                    continue;
                };
                if !seen.remember(&child, Instant::now()) {
                    continue;
                }
                let Some((end, e2)) = keys.back.answer(end_ex, &[]) else {
                    continue;
                };
                let Some((front, b2)) = keys.front.answer(front_ex, &e2) else {
                    continue;
                };
                drop(conn.take_tap());
                conn.queue(&b2);
                if conn.flush().is_ok() {
                    pending = Some(XLink {
                        conn,
                        end: End::new(front, end, false),
                    });
                }
            } else {
                cover(conn, &cfg);
            }
        }
        if fds[0].revents & libc::POLLIN != 0 {
            accept_fresh(&listener, &mut fresh, &cfg)?;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn temporary_route_failure_retries_but_configuration_errors_stop() {
        for code in [libc::ENETUNREACH, libc::EHOSTUNREACH, libc::EPIPE, libc::ENETDOWN] {
            assert!(retry_connection(io::Error::from_raw_os_error(code).kind()));
        }
        assert!(!retry_connection(io::ErrorKind::InvalidInput));
        assert!(!retry_connection(io::ErrorKind::PermissionDenied));
    }

    #[test]
    fn tun_batch_stops_at_backpressure_and_preserves_packet_order() {
        use std::os::fd::OwnedFd;
        use std::os::unix::net::UnixDatagram;
        let (reader, writer) = UnixDatagram::pair().unwrap();
        reader.set_nonblocking(true).unwrap();
        let tun = Tun::attached(OwnedFd::from(reader).into(), "10.77.0.2".parse().unwrap()).unwrap();
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let socket = TcpStream::connect(listener.local_addr().unwrap()).unwrap();
        let _peer = listener.accept().unwrap();
        let mut pipe = Pipe::shaped(socket, Shape::Raw).unwrap();
        let root = hkdf::Hkdf::<Sha256>::from_prk(&[7; 32]).unwrap();
        let front = Channel::new(&root, b"front", &[9; 32], true, false, 0, 0);
        let (back, _) = crate::wire::test_endpoints();
        let mut end = End::new(front, back, true);
        let mut packet = [0x45, 0, 0, 20, 0, 0, 0, 0, 64, 1, 0, 0, 10, 77, 0, 2, 8, 8, 8, 8];
        for id in 1..=6 {
            packet[5] = id;
            writer.send(&packet).unwrap();
        }
        end.forward_tun(&tun, true, 4, &mut pipe).unwrap();
        assert!(!pipe.writable());
        end.flow.ready = true;
        end.forward_tun(&tun, true, pipe.tun_budget(), &mut pipe).unwrap();
        assert_eq!(end.front.next_pn(), 1);
        end.forward_tun(&tun, true, 4, &mut pipe).unwrap();
        assert_eq!(end.front.next_pn(), 5);
        while pipe.can_queue() {
            pipe.queue(&packet);
        }
        end.forward_tun(&tun, true, 4, &mut pipe).unwrap();
        assert_eq!(tun.read(true).unwrap().unwrap()[5], 6);
        assert!(tun.read(true).unwrap().is_none());
    }

    #[test]
    fn first_records_remain_unique_for_the_entire_clock_window() {
        let start = Instant::now();
        let mut seen = Recent::default();
        assert!(seen.remember(b"first", start));
        assert!(!seen.remember(b"first", start + Duration::from_secs(2 * CLOCK_SKEW)));
        assert!(seen.remember(b"first", start + Duration::from_secs(2 * CLOCK_SKEW + 1)));
        for i in 1u32..256 {
            assert!(seen.remember(&i.to_be_bytes(), start + Duration::from_secs(122)));
        }
        assert!(!seen.remember(b"full", start + Duration::from_secs(122)));
    }
}
