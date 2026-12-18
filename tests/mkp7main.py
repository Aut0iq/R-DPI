t = open('/mnt/f/Proto/src/main.rs').read()

# usage text
old = '''Common options:
  --pad BYTES     padding profile on relay legs: 0 (control), 32 (base), 64 (max)'''
new = '''Common options:
  --pad BYTES     padding profile on relay legs: 0 (control), 32 (base), 64 (max)
  --jitter MS     random per-frame send delay 0..MS on relay legs (0 default)
  --dns IP:PORT   on c: DNS stub listen address (e.g. 127.0.0.53:53);
                  on x: upstream resolver the exit forwards to (e.g. 1.1.1.1:53)'''
assert old in t
t = t.replace(old, new)

# parse_tcp_options gains dns out-param
old = '''fn parse_tcp_options(
    options: &[String],
    tcp: &mut bool,
    cfg: &mut tcpnode::TcpCfg,
    pad: &mut usize,
    jitter: &mut u64,
) -> Result<(), Box<dyn Error>> {'''
new = '''fn parse_tcp_options(
    options: &[String],
    tcp: &mut bool,
    cfg: &mut tcpnode::TcpCfg,
    pad: &mut usize,
    jitter: &mut u64,
    dns: &mut Option<SocketAddr>,
) -> Result<(), Box<dyn Error>> {'''
assert old in t
t = t.replace(old, new)

old = '''            "--jitter" => {
                i += 1;
                let value: u64 = options
                    .get(i)
                    .ok_or("--jitter needs milliseconds")?
                    .parse()
                    .map_err(|_| "--jitter expects milliseconds")?;
                if value > 100 {
                    return Err("--jitter accepts at most 100 ms".into());
                }
                *jitter = value;
            }'''
new = '''            "--jitter" => {
                i += 1;
                let value: u64 = options
                    .get(i)
                    .ok_or("--jitter needs milliseconds")?
                    .parse()
                    .map_err(|_| "--jitter expects milliseconds")?;
                if value > 100 {
                    return Err("--jitter accepts at most 100 ms".into());
                }
                *jitter = value;
            }
            "--dns" => {
                i += 1;
                *dns = Some(address(options.get(i).ok_or("--dns needs IP:PORT")?, false)?);
            }'''
assert old in t
t = t.replace(old, new)

# call sites: relay has no dns
old = '''            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad, &mut jitter)?;
            let listen = address(bind, true)?;'''
new = '''            let mut dns = None;
            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad, &mut jitter, &mut dns)?;
            let listen = address(bind, true)?;'''
assert old in t
t = t.replace(old, new)

old = '''            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad, &mut jitter)?;
            let peer = address(addr, role == "x")?;'''
new = '''            let mut dns = None;
            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad, &mut jitter, &mut dns)?;
            let peer = address(addr, role == "x")?;'''
assert old in t
t = t.replace(old, new)

# pass through to node::exit / node::client
old = '''                ("x", false) => node::exit(peer, tun, keys, reliable)?,
                ("x", true) => tcpnode::exit(peer, tun, keys, cfg)?,
                ("c", false) => node::client(peer, tun, keys, reliable)?,'''
new = '''                ("x", false) => node::exit(peer, tun, keys, reliable, dns)?,
                ("x", true) => tcpnode::exit(peer, tun, keys, cfg)?,
                ("c", false) => node::client(peer, tun, keys, reliable, dns)?,'''
assert old in t
t = t.replace(old, new)

open('/mnt/f/Proto/src/main.rs', 'w', newline='\n').write(t)

# android native: run_once gained a param
a = open('/mnt/f/Proto/android/native/src/lib.rs').read()
old = '''Client::new(tun, keys, false).run_once(&UdpSocket::from(socket), Some(cancel), || {'''
new = '''Client::new(tun, keys, false).run_once(&UdpSocket::from(socket), Some(cancel), || {'''
# find actual call shape first
print('android snippet check:', 'run_once' in a)
open('/mnt/f/Proto/src/main.rs', 'w', newline='\n').write(t) if False else None
print('main patched')
