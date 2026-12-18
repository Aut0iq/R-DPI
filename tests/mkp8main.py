t = open('/mnt/f/Proto/src/main.rs').read()

# usage
old = '''  --dns IP:PORT   on c: DNS stub listen address (e.g. 127.0.0.53:53);
                  on x: upstream resolver the exit forwards to (e.g. 1.1.1.1:53)'''
new = '''  --dns IP:PORT   on c: DNS stub listen address (e.g. 127.0.0.53:53);
                  on x: upstream resolver the exit forwards to (e.g. 1.1.1.1:53)
  --policy FILE   on c: split tunneling policy (needs --dns, UDP mode)
  --geoip FILE    on c: plain-text country prefixes "CC CIDR" for the policy'''
assert old in t
t = t.replace(old, new)

# parse flags: policy/geoip are positional-free options; extend parse_tcp_options
old = '''fn parse_tcp_options(
    options: &[String],
    tcp: &mut bool,
    cfg: &mut tcpnode::TcpCfg,
    pad: &mut usize,
    jitter: &mut u64,
    dns: &mut Option<SocketAddr>,
) -> Result<(), Box<dyn Error>> {'''
new = '''fn parse_tcp_options(
    options: &[String],
    tcp: &mut bool,
    cfg: &mut tcpnode::TcpCfg,
    pad: &mut usize,
    jitter: &mut u64,
    dns: &mut Option<SocketAddr>,
    policy: &mut Option<std::path::PathBuf>,
    geo: &mut Option<std::path::PathBuf>,
) -> Result<(), Box<dyn Error>> {'''
assert old in t
t = t.replace(old, new)

old = '''            "--dns" => {
                i += 1;
                *dns = Some(address(options.get(i).ok_or("--dns needs IP:PORT")?, false)?);
            }'''
new = '''            "--dns" => {
                i += 1;
                *dns = Some(address(options.get(i).ok_or("--dns needs IP:PORT")?, false)?);
            }
            "--policy" => {
                i += 1;
                *policy = Some(options.get(i).ok_or("--policy needs a file")?.into());
            }
            "--geoip" => {
                i += 1;
                *geo = Some(options.get(i).ok_or("--geoip needs a file")?.into());
            }'''
assert old in t
t = t.replace(old, new)

# call sites: relay
old = '''            let mut dns = None;
            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad, &mut jitter, &mut dns)?;
            let listen = address(bind, true)?;'''
new = '''            let mut dns = None;
            let mut unused_p = None;
            let mut unused_g = None;
            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad, &mut jitter, &mut dns, &mut unused_p, &mut unused_g)?;
            let listen = address(bind, true)?;'''
assert old in t
t = t.replace(old, new)

old = '''            let mut dns = None;
            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad, &mut jitter, &mut dns)?;
            let peer = address(addr, role == "x")?;'''
new = '''            let mut dns = None;
            let mut policy = None;
            let mut geo = None;
            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad, &mut jitter, &mut dns, &mut policy, &mut geo)?;
            let peer = address(addr, role == "x")?;'''
assert old in t
t = t.replace(old, new)

# node::client invocation: build split state
old = '''                ("c", false) => node::client(peer, tun, keys, reliable, dns)?,'''
new = '''                ("c", false) => {
                    let split = match &policy {
                        Some(path) => Some(node::Split::load(
                            path,
                            geo.as_deref(),
                            dev,
                        )?),
                        None => None,
                    };
                    node::client(peer, tun, keys, reliable, dns, split)?;
                }'''
assert old in t
t = t.replace(old, new)
open('/mnt/f/Proto/src/main.rs', 'w', newline='\n').write(t)
print('main stage ok')
