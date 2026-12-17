import io
src = open('/mnt/f/Proto/src/tcpnode.rs').read()

src = src.replace('use crate::stream::Pipe;', 'use crate::stream::{Pipe, Shape};')

src = src.replace('''fn dial_tcp(''', '''#[derive(Clone, Default)]
pub struct TcpCfg {
    // TLS 1.3 outer shape with this cover SNI when set.
    pub tls: Option<String>,
    // Probe relay target host:port for connections that never authenticate.
    pub cover: Option<String>,
}

impl TcpCfg {
    pub fn shape(&self, server: bool) -> Shape {
        match &self.tls {
            Some(sni) => Shape::Tls { sni: sni.clone(), server },
            None => Shape::Raw,
        }
    }
}

fn dial_tcp(''', 1)

src = src.replace('''pub struct StreamClient {
    keys: Keys,
}

impl StreamClient {
    pub fn new(keys: Keys) -> Self {
        Self { keys }
    }''', '''pub struct StreamClient {
    keys: Keys,
    cfg: TcpCfg,
}

impl StreamClient {
    pub fn new(keys: Keys, cfg: TcpCfg) -> Self {
        Self { keys, cfg }
    }''')

src = src.replace('''        let mut pipe = Pipe::new(stream)?;
        let Some(mut end) = dial_tcp(&mut pipe, &self.keys, cancel)? else {''', '''        let mut pipe = Pipe::shaped(stream, self.cfg.shape(false))?;
        let Some(mut end) = dial_tcp(&mut pipe, &self.keys, cancel)? else {''')

src = src.replace('''pub fn client(remote: SocketAddr, tun: Tun, keys: Keys) -> io::Result<()> {
    let client = StreamClient::new(keys);''', '''pub fn client(remote: SocketAddr, tun: Tun, keys: Keys, cfg: TcpCfg) -> io::Result<()> {
    let client = StreamClient::new(keys, cfg);''')

src = src.replace('''struct Upstream {
    pipe: Option<Pipe>,
    retry_at: Instant,
    remote: SocketAddr,
}''', '''struct Upstream {
    pipe: Option<Pipe>,
    retry_at: Instant,
    remote: SocketAddr,
    shape: Shape,
}''')

src = src.replace('''        if let Ok(stream) = TcpStream::connect_timeout(&self.remote, Duration::from_secs(3)) {
            if let Ok(pipe) = Pipe::new(stream) {''', '''        if let Ok(stream) = TcpStream::connect_timeout(&self.remote, Duration::from_secs(3)) {
            if let Ok(pipe) = Pipe::shaped(stream, self.shape.clone()) {''')

src = src.replace('''pub fn relay(bind: SocketAddr, exit: SocketAddr, keys: Keys) -> io::Result<()> {
    let listener = TcpListener::bind(bind)?;
    listener.set_nonblocking(true)?;
    eprintln!("listening on {bind} (tcp)");
    let mut up = Upstream {
        pipe: None,
        retry_at: Instant::now(),
        remote: exit,
    };''', '''pub fn relay(bind: SocketAddr, exit: SocketAddr, keys: Keys, cfg: TcpCfg) -> io::Result<()> {
    let listener = TcpListener::bind(bind)?;
    listener.set_nonblocking(true)?;
    eprintln!("listening on {bind} (tcp)");
    let mut up = Upstream {
        pipe: None,
        retry_at: Instant::now(),
        remote: exit,
        shape: cfg.shape(false),
    };''')

src = src.replace('pub fn exit(bind: SocketAddr, tun: Tun, keys: Keys) -> io::Result<()> {', 'pub fn exit(bind: SocketAddr, tun: Tun, keys: Keys, cfg: TcpCfg) -> io::Result<()> {')

open('/mnt/f/Proto/src/tcpnode.rs','w').write(src)
print('ok')
