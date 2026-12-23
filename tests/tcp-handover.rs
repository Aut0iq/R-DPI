//! Run actual R and X in this test process on loopback. A datagram pair
//! stands in for X's TUN, so CI needs neither root nor an external network.
use rdpi::{
    session::{self, Keys},
    tcpnode::{self, TcpCfg},
    tun::Tun,
    wire::{Channel, Kind},
};
use std::fs::File;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::os::fd::OwnedFd;
use std::os::unix::net::UnixDatagram;
use std::time::Duration;

fn keys(role: u8, a: u8, b: u8) -> Keys {
    let mut profile = [0; 81];
    profile[0] = role;
    profile[17..49].fill(a);
    profile[49..].fill(b);
    session::decode(role, &profile).unwrap()
}

fn put(sock: &mut TcpStream, data: &[u8]) {
    sock.write_all(&(data.len() as u16).to_be_bytes()).unwrap();
    sock.write_all(data).unwrap();
}

fn get(sock: &mut TcpStream) -> Vec<u8> {
    let mut len = [0; 2];
    sock.read_exact(&mut len).unwrap();
    let mut body = vec![0; u16::from_be_bytes(len) as usize];
    sock.read_exact(&mut body).unwrap();
    body
}

struct Client {
    socket: TcpStream,
    a: Channel,
    e: Channel,
    hello: Vec<u8>,
}

impl Client {
    fn open(addr: SocketAddr) -> Self {
        let c = keys(b'c', 1, 3);
        let mut socket = (0..100)
            .find_map(|_| {
                let stream = TcpStream::connect(addr).ok();
                if stream.is_none() {
                    std::thread::sleep(Duration::from_millis(10));
                }
                stream
            })
            .unwrap();
        socket
            .set_read_timeout(Some(Duration::from_secs(3)))
            .unwrap();
        let (mut e, e1) = c.back.initiate(&[]).unwrap();
        let (mut a, hello) = c.front.initiate(&e1).unwrap();
        put(&mut socket, &hello);
        let (a, e2) = c.front.finish(&mut a, &get(&mut socket)).unwrap();
        let (e, _) = c.back.finish(&mut e, &e2).unwrap();
        Self {
            socket,
            a,
            e,
            hello,
        }
    }

    fn send(&mut self, kind: Kind, body: &[u8]) {
        let inner = self.e.seal(kind, body).unwrap();
        put(&mut self.socket, &self.a.seal(Kind::Relay, &inner).unwrap());
    }

    fn check(&mut self, ready: bool) {
        if ready {
            self.send(Kind::Ctrl, &[0, 0, 0, 0, 0, 0, 0, 0, 1]);
        } else {
            self.send(Kind::Ping, &[]);
        }
        let reply = self.a.open(&get(&mut self.socket)).unwrap();
        assert_eq!(self.e.open(&reply.body).unwrap().kind, Kind::Ack);
    }
}

#[test]
fn active_survives_duplicate_and_unconfirmed_successor() {
    let (a, b) = UnixDatagram::pair().unwrap();
    a.set_nonblocking(true).unwrap();
    b.set_read_timeout(Some(Duration::from_millis(100)))
        .unwrap();
    let tun = Tun::attached(File::from(OwnedFd::from(a)), "10.77.1.2".parse().unwrap()).unwrap();
    let listener = || TcpListener::bind("127.0.0.1:0").unwrap();
    let x = listener();
    let r = listener();
    let exit = x.local_addr().unwrap();
    let relay = r.local_addr().unwrap();
    drop((x, r));
    std::thread::spawn(move || {
        tcpnode::exit(exit, tun, keys(b'x', 2, 3), TcpCfg::default()).unwrap()
    });
    for i in 0..100 {
        if TcpStream::connect(exit).is_ok() {
            break;
        }
        assert!(i < 99);
        std::thread::sleep(Duration::from_millis(10));
    }
    std::thread::spawn(move || {
        tcpnode::relay(relay, exit, keys(b'r', 1, 2), TcpCfg::default()).unwrap()
    });
    let mut active = Client::open(relay);
    active.check(true);
    active.check(false);
    let mut repeat = TcpStream::connect(relay).unwrap();
    repeat
        .set_read_timeout(Some(Duration::from_secs(2)))
        .unwrap();
    put(&mut repeat, &active.hello);
    assert_eq!(repeat.read(&mut [0]).unwrap(), 0);
    active.check(false);
    // Completing both hellos is not sufficient. Withhold READY until the
    // candidate deadline expires and exercise the old link all the while.
    let mut abandoned = Client::open(relay);
    for _ in 0..6 {
        std::thread::sleep(Duration::from_secs(1));
        active.check(false);
    }
    assert_eq!(abandoned.socket.read(&mut [0]).unwrap(), 0);
    let mut next = Client::open(relay);
    let mut packet = [0; 20];
    packet[0] = 0x45;
    packet[3] = 20;
    packet[12..].copy_from_slice(&[10, 77, 1, 2, 192, 0, 2, 1]);
    next.send(Kind::Ip, &packet);
    assert!(matches!(
        b.recv(&mut [0; 32]).unwrap_err().kind(),
        std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut
    ));
    active.check(false);
    next.check(true);
    next.check(false);
    next.send(Kind::Ip, &packet);
    let mut received = [0; 20];
    assert_eq!(b.recv(&mut received).unwrap(), packet.len());
    assert_eq!(received, packet);
    assert_eq!(active.socket.read(&mut [0]).unwrap(), 0);
}
