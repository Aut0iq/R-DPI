use std::collections::VecDeque;
use std::io;
use std::net::{SocketAddr, UdpSocket};
use std::os::fd::{AsRawFd, RawFd};
use std::time::{Duration, Instant};

use sha2::{Digest, Sha256};

use crate::session::{CLOCK_SKEW, Exchange, Keys, MAX_INIT, MIN_INIT};
use crate::transport::Transport;
use crate::tun::Tun;
use crate::wire::{Channel, Kind, MAX_WIRE};

const IDLE: Duration = Duration::from_secs(75);
const PENDING: Duration = Duration::from_secs(20);
const TICK: Duration = Duration::from_millis(250);

fn connect(peer: SocketAddr) -> io::Result<UdpSocket> {
    let sock = UdpSocket::bind(if peer.is_ipv4() {
        "0.0.0.0:0"
    } else {
        "[::]:0"
    })?;
    sock.connect(peer)?;
    sock.set_nonblocking(true)?;
    Ok(sock)
}

fn wait(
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
    ];
    let timeout = libc::timespec {
        tv_sec: 0,
        tv_nsec: delay.min(TICK).as_nanos() as _,
    };
    // Android closes the writer of a pipe to interrupt both the handshake and the data loop.
    let n = unsafe { libc::ppoll(fds.as_mut_ptr(), fds.len() as _, &timeout, std::ptr::null()) };
    if n < 0 {
        let error = io::Error::last_os_error();
        if error.kind() == io::ErrorKind::Interrupted {
            return Ok((false, false));
        }
        return Err(error);
    }
    if fds[2].revents != 0 {
        return Err(io::Error::new(io::ErrorKind::Interrupted, "client stopped"));
    }
    if fds
        .iter()
        .any(|p| p.revents & (libc::POLLHUP | libc::POLLNVAL) != 0)
    {
        return Err(io::Error::other("device or socket closed"));
    }
    Ok((fds[0].revents != 0, fds[1].revents != 0))
}

fn transient(error: &io::Error) -> bool {
    matches!(
        error.kind(),
        io::ErrorKind::WouldBlock
            | io::ErrorKind::Interrupted
            | io::ErrorKind::ConnectionRefused
            | io::ErrorKind::NetworkUnreachable
            | io::ErrorKind::HostUnreachable
    ) || error.raw_os_error() == Some(libc::ENOBUFS)
}

fn receive(sock: &UdpSocket) -> io::Result<Option<(SocketAddr, Vec<u8>)>> {
    // One extra byte prevents an oversized datagram being accepted as a valid prefix.
    let mut buf = [0; MAX_WIRE + 1];
    match sock.recv_from(&mut buf) {
        Ok((n, peer)) if n <= MAX_WIRE => Ok(Some((peer, buf[..n].to_vec()))),
        Ok(_) => Ok(None),
        Err(e) if transient(&e) => Ok(None),
        Err(e) => Err(e),
    }
}

fn send(sock: &UdpSocket, to: Option<SocketAddr>, data: &[u8]) -> io::Result<()> {
    let result = match to {
        Some(addr) => sock.send_to(data, addr),
        None => sock.send(data),
    };
    match result {
        Ok(_) => Ok(()),
        Err(e) if transient(&e) => Ok(()),
        Err(e) if e.raw_os_error() == Some(libc::EMSGSIZE) => Err(io::Error::other(
            "outer datagram exceeds path MTU; reduce MTU on both TUNs",
        )),
        Err(e) => Err(e),
    }
}

enum Device {
    Upstream(UdpSocket),
    Local {
        tun: Tun,
        client: bool,
        reliable: bool,
    },
}

enum Payload {
    Transit(Box<Channel>),
    Endpoint(Box<Transport>),
}

struct Circuit {
    peer: SocketAddr,
    front: Channel,
    payload: Payload,
    created: Instant,
    last_in: Instant,
}

impl Circuit {
    fn new(peer: SocketAddr, front: Channel, back: Channel, device: &Device) -> Self {
        let payload = match device {
            Device::Upstream(_) => Payload::Transit(Box::new(back)),
            Device::Local {
                client, reliable, ..
            } => Payload::Endpoint(Box::new(Transport::new(back, *client, *reliable))),
        };
        let now = Instant::now();
        Self {
            peer,
            front,
            payload,
            created: now,
            last_in: now,
        }
    }

    fn expired(&self, client: bool) -> bool {
        let lifetime = Duration::from_secs(if client { 3300 } else { 3600 });
        self.created.elapsed() >= lifetime
            || self.last_in.elapsed() >= IDLE
            || self.front.next_pn() >= (1 << 32) - 1
            || matches!(&self.payload, Payload::Endpoint(t) if t.failed)
    }

    fn inbound(&mut self, device: &Device, peer: SocketAddr, data: &[u8]) -> io::Result<bool> {
        if peer != self.peer {
            return Ok(false);
        }
        let Some(outer) = self.front.open(data) else {
            return Ok(false);
        };
        let ok = match (&mut self.payload, device) {
            (Payload::Transit(back), Device::Upstream(up)) => {
                // R never has an E profile. The authenticated body is copied unchanged.
                let Some(packet) = back.seal(Kind::Relay, &outer.body) else {
                    return Ok(false);
                };
                send(up, None, &packet)?;
                true
            }
            (Payload::Endpoint(flow), Device::Local { tun, client, .. }) => {
                flow.receive(&outer.body, Instant::now(), |p| tun.deliver(p, !client))?
            }
            _ => unreachable!(),
        };
        if ok {
            self.last_in = Instant::now();
        }
        Ok(ok)
    }

    fn outbound(&mut self, sock: &UdpSocket, inner: &[u8]) -> io::Result<()> {
        if let Some(msg) = self.front.seal(Kind::Relay, inner) {
            send(sock, Some(self.peer), &msg)?;
        }
        Ok(())
    }

    fn forward_tun_packet(&mut self, device: &Device, sock: &UdpSocket) -> io::Result<()> {
        if let (Payload::Endpoint(flow), Device::Local { tun, client, .. }) =
            (&mut self.payload, device)
        {
            if let Some(ip) = tun.read(*client)? {
                if let Some(inner) = flow.ip(ip, Instant::now()) {
                    self.outbound(sock, &inner)?;
                }
            }
        }
        Ok(())
    }

    fn prepare(
        &mut self,
        device: &Device,
        sock: &UdpSocket,
    ) -> io::Result<(Option<RawFd>, Duration)> {
        match (&mut self.payload, device) {
            (Payload::Transit(_), Device::Upstream(up)) => Ok((Some(up.as_raw_fd()), TICK)),
            (Payload::Endpoint(flow), Device::Local { tun, .. }) => {
                let now = Instant::now();
                let next = flow.tick(now);
                let fd = flow.can_read(now).then(|| tun.fd());
                let delay = flow.wait(now);
                if let Some(msg) = next {
                    self.outbound(sock, &msg)?;
                }
                Ok((fd, delay))
            }
            _ => unreachable!(),
        }
    }
}

fn dial(
    sock: &UdpSocket,
    remote: SocketAddr,
    device: &Device,
    keys: &Keys,
    cancel: Option<RawFd>,
) -> io::Result<Option<Circuit>> {
    let (mut e, e1) = keys
        .back
        .initiate(&[])
        .ok_or_else(|| io::Error::other("E init failed"))?;
    let (mut a, a1) = keys
        .front
        .initiate(&e1)
        .ok_or_else(|| io::Error::other("A init failed"))?;
    for millis in [500, 1000, 2000, 4000, 4000, 4000] {
        send(sock, None, &a1)?;
        let deadline = Instant::now() + Duration::from_millis(millis);
        while Instant::now() < deadline {
            if !wait(
                sock,
                None,
                deadline.saturating_duration_since(Instant::now()),
                cancel,
            )?
            .0
            {
                continue;
            }
            let Some((_, reply)) = receive(sock)? else {
                continue;
            };
            let Some((front, e2)) = keys.front.finish(&mut a, &reply) else {
                continue;
            };
            let Some((back, _)) = keys.back.finish(&mut e, &e2) else {
                return Ok(None);
            };
            return Ok(Some(Circuit::new(remote, front, back, device)));
        }
    }
    Ok(None)
}

pub struct Client {
    device: Device,
    keys: Keys,
}

impl Client {
    pub fn new(tun: Tun, keys: Keys, reliable: bool) -> Self {
        Self {
            device: Device::Local {
                tun,
                client: true,
                reliable,
            },
            keys,
        }
    }

    pub fn run_once(
        &self,
        sock: &UdpSocket,
        cancel: Option<RawFd>,
        ready: impl FnOnce(),
    ) -> io::Result<()> {
        sock.set_nonblocking(true)?;
        let Some(mut active) = dial(sock, sock.peer_addr()?, &self.device, &self.keys, cancel)?
        else {
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "handshake timed out",
            ));
        };
        let mut notify = Some(ready);
        while !active.expired(true) {
            let (fd, delay) = active.prepare(&self.device, sock)?;
            if matches!(&active.payload, Payload::Endpoint(t) if t.ready) {
                if let Some(f) = notify.take() {
                    f();
                }
            }
            let (network, local) = wait(sock, fd, delay, cancel)?;
            if local {
                active.forward_tun_packet(&self.device, sock)?;
            }
            if network {
                if let Some((peer, data)) = receive(sock)? {
                    active.inbound(&self.device, peer, &data)?;
                }
            }
        }
        Ok(())
    }
}

pub fn client(remote: SocketAddr, tun: Tun, keys: Keys, reliable: bool) -> io::Result<()> {
    let client = Client::new(tun, keys, reliable);
    loop {
        let sock = connect(remote)?;
        if let Err(e) = client.run_once(&sock, None, || eprintln!("C: end-to-end session ready")) {
            if e.kind() != io::ErrorKind::TimedOut {
                return Err(e);
            }
        }
        eprintln!("C: session expired or handshake timed out; reconnecting");
        std::thread::sleep(Duration::from_secs(1));
    }
}

enum Step {
    WaitExit(Box<(Exchange, Exchange)>),
    WaitProof(Box<Circuit>),
}

struct Pending {
    peer: SocketAddr,
    request: Vec<u8>,
    cached: Vec<u8>,
    since: Instant,
    sent: Instant,
    step: Step,
}

impl Pending {
    fn transmit(&self, listener: &UdpSocket, device: &Device) -> io::Result<()> {
        match (&self.step, device) {
            (Step::WaitExit(_), Device::Upstream(up)) => send(up, None, &self.cached),
            (Step::WaitProof(_), _) => send(listener, Some(self.peer), &self.cached),
            _ => unreachable!(),
        }
    }
}

struct Server {
    sock: UdpSocket,
    device: Device,
    keys: Keys,
    active: Option<Circuit>,
    pending: Option<Pending>,
    seen: VecDeque<(Instant, [u8; 32])>,
    next_init: Instant,
}

impl Server {
    fn start(&mut self, peer: SocketAddr, request: Vec<u8>) -> io::Result<()> {
        let now = Instant::now();
        if !(MIN_INIT..=MAX_INIT).contains(&request.len()) || now < self.next_init {
            return Ok(());
        }
        self.next_init = now + Duration::from_millis(10);
        let Some((first, child)) = self.keys.front.accept(&request) else {
            return Ok(());
        };
        // On X cache E1, not B1: a compromised relay can rewrap an old E1 in a fresh B1.
        let fingerprint: [u8; 32] = match self.device {
            Device::Upstream(_) => Sha256::digest(&request).into(),
            Device::Local { .. } => Sha256::digest(&child).into(),
        };
        while self
            .seen
            .front()
            .is_some_and(|(at, _)| at.elapsed().as_secs() > CLOCK_SKEW * 2)
        {
            self.seen.pop_front();
        }
        if self.seen.len() >= 256 || self.seen.iter().any(|(_, old)| *old == fingerprint) {
            return Ok(());
        }
        let (step, cached) = match &self.device {
            Device::Upstream(_) => {
                let Some((second, packet)) = self.keys.back.initiate(&child) else {
                    return Ok(());
                };
                (Step::WaitExit(Box::new((first, second))), packet)
            }
            Device::Local { .. } => {
                let Some((second, _)) = self.keys.back.accept(&child) else {
                    return Ok(());
                };
                let Some((end, e2)) = self.keys.back.answer(second, &[]) else {
                    return Ok(());
                };
                let Some((front, b2)) = self.keys.front.answer(first, &e2) else {
                    return Ok(());
                };
                let circuit = Circuit::new(peer, front, end, &self.device);
                (Step::WaitProof(Box::new(circuit)), b2)
            }
        };
        self.seen.push_back((now, fingerprint));
        let pending = Pending {
            peer,
            request,
            cached,
            since: now,
            sent: now,
            step,
        };
        pending.transmit(&self.sock, &self.device)?;
        self.pending = Some(pending);
        Ok(())
    }

    fn front(&mut self, peer: SocketAddr, data: Vec<u8>) -> io::Result<()> {
        if let Some(active) = &mut self.active {
            if active.inbound(&self.device, peer, &data)? {
                return Ok(());
            }
        }
        let Some(pending) = &mut self.pending else {
            return self.start(peer, data);
        };
        if peer != pending.peer {
            return Ok(());
        }
        if pending.request == data {
            if pending.sent.elapsed() >= Duration::from_millis(200) {
                pending.transmit(&self.sock, &self.device)?;
                pending.sent = Instant::now();
            }
        } else if let Step::WaitProof(candidate) = &mut pending.step {
            if candidate.inbound(&self.device, peer, &data)? {
                // No unauthenticated packet or replay of a hello replaces the active circuit.
                if let Some(Pending {
                    step: Step::WaitProof(link),
                    ..
                }) = self.pending.take()
                {
                    self.active = Some(*link);
                    eprintln!("session established");
                }
            }
        }
        Ok(())
    }

    fn upstream(&mut self, data: &[u8]) -> io::Result<()> {
        if let Some(active) = &mut self.active {
            if let Payload::Transit(back) = &mut active.payload {
                if let Some(frame) = back.open(data) {
                    return active.outbound(&self.sock, &frame.body);
                }
            }
        }
        let Some(Pending {
            step: Step::WaitExit(pair),
            ..
        }) = &mut self.pending
        else {
            return Ok(());
        };
        let Some((back, e2)) = self.keys.back.finish(&mut pair.1, data) else {
            return Ok(());
        };
        let Some(mut pending) = self.pending.take() else {
            return Ok(());
        };
        let Step::WaitExit(exchanges) = pending.step else {
            unreachable!()
        };
        let Some((front, a2)) = self.keys.front.answer(exchanges.0, &e2) else {
            return Ok(());
        };
        let link = Circuit::new(pending.peer, front, back, &self.device);
        pending.step = Step::WaitProof(Box::new(link));
        pending.cached = a2;
        pending.sent = Instant::now();
        pending.transmit(&self.sock, &self.device)?;
        self.pending = Some(pending);
        Ok(())
    }

    fn run(mut self) -> io::Result<()> {
        loop {
            if self
                .pending
                .as_ref()
                .is_some_and(|p| p.since.elapsed() >= PENDING)
            {
                self.pending = None;
            }
            if self.active.as_ref().is_some_and(|c| c.expired(false)) {
                self.active = None;
            }
            let (fd, delay) = match (&mut self.active, &self.device) {
                (Some(active), device) => active.prepare(device, &self.sock)?,
                (None, Device::Upstream(up)) => (Some(up.as_raw_fd()), TICK),
                (None, Device::Local { .. }) => (None, TICK),
            };
            let (network, local) = wait(&self.sock, fd, delay, None)?;
            if local {
                match &self.device {
                    Device::Upstream(up) => {
                        if let Some((_, data)) = receive(up)? {
                            self.upstream(&data)?;
                        }
                    }
                    Device::Local { .. } => {
                        if let Some(active) = &mut self.active {
                            active.forward_tun_packet(&self.device, &self.sock)?;
                        }
                    }
                }
            }
            if network {
                if let Some((peer, data)) = receive(&self.sock)? {
                    self.front(peer, data)?;
                }
            }
        }
    }
}

fn serve(bind: SocketAddr, keys: Keys, device: Device) -> io::Result<()> {
    let sock = UdpSocket::bind(bind)?;
    sock.set_nonblocking(true)?;
    eprintln!("listening on {bind}");
    Server {
        sock,
        keys,
        device,
        active: None,
        pending: None,
        seen: VecDeque::new(),
        next_init: Instant::now(),
    }
    .run()
}

pub fn relay(bind: SocketAddr, exit: SocketAddr, keys: Keys) -> io::Result<()> {
    let up = connect(exit)?;
    if bind.port() == exit.port()
        && bind.ip().is_unspecified()
        && up.local_addr()?.ip() == exit.ip()
    {
        return Err(io::Error::other(
            "relay loop: exit points to local listener",
        ));
    }
    serve(bind, keys, Device::Upstream(up))
}

pub fn exit(bind: SocketAddr, tun: Tun, keys: Keys, reliable: bool) -> io::Result<()> {
    serve(
        bind,
        keys,
        Device::Local {
            tun,
            client: false,
            reliable,
        },
    )
}
