src = open('/mnt/f/Proto/src/main.rs').read()

src = src.replace('''proto r|x|c ... --tcp   use the TCP transport instead of UDP";''', '''proto r|x|c ... --tcp   use the TCP transport instead of UDP

TCP transport options:
  --tls SNI       wrap streams in a TLS 1.3 shape with this cover name
  --cover H:PORT  relay connections that never authenticate to this site";''')

src = src.replace('''        [role, file, bind, remote, options @ ..] if role == "r" => {
            let tcp = match options {
                [] => false,
                [flag] if flag == "--tcp" => true,
                _ => return Err(USAGE.into()),
            };
            let listen = address(bind, true)?;
            let exit = address(remote, false)?;
            if listen == exit {
                return Err("the relay cannot point to its own listener".into());
            }
            let keys = session::load(b'r', file)?;
            if tcp {
                tcpnode::relay(listen, exit, keys)?;
            } else {
                node::relay(listen, exit, keys)?;
            }
        }''', '''        [role, file, bind, remote, options @ ..] if role == "r" => {
            let (mut tcp, mut cfg) = (false, tcpnode::TcpCfg::default());
            parse_tcp_options(options, &mut tcp, &mut cfg)?;
            let listen = address(bind, true)?;
            let exit = address(remote, false)?;
            if listen == exit {
                return Err("the relay cannot point to its own listener".into());
            }
            let keys = session::load(b'r', file)?;
            if tcp {
                tcpnode::relay(listen, exit, keys, cfg)?;
            } else {
                node::relay(listen, exit, keys)?;
            }
        }''')

src = src.replace('''            let (mut reliable, mut tcp) = (false, false);
            for flag in options {
                match flag.as_str() {
                    "--reliable" => reliable = true,
                    "--tcp" => tcp = true,
                    _ => return Err(USAGE.into()),
                }
            }''', '''            let (mut reliable, mut tcp) = (false, false);
            let mut cfg = tcpnode::TcpCfg::default();
            for flag in options {
                match flag.as_str() {
                    "--reliable" => reliable = true,
                    "--tcp" => tcp = true,
                    _ => {}
                }
            }
            parse_tcp_options(options, &mut tcp, &mut cfg)?;''')

src = src.replace('''                ("x", false) => node::exit(peer, tun, keys, reliable)?,
                ("x", true) => tcpnode::exit(peer, tun, keys)?,
                ("c", false) => node::client(peer, tun, keys, reliable)?,
                ("c", true) => tcpnode::client(peer, tun, keys)?,''', '''                ("x", false) => node::exit(peer, tun, keys, reliable)?,
                ("x", true) => tcpnode::exit(peer, tun, keys, cfg)?,
                ("c", false) => node::client(peer, tun, keys, reliable)?,
                ("c", true) => tcpnode::client(peer, tun, keys, cfg)?,''')

src = src.replace('''fn address(text: &str, listen: bool) -> Result<SocketAddr, Box<dyn Error>> {''', '''fn parse_tcp_options(
    options: &[String],
    tcp: &mut bool,
    cfg: &mut tcpnode::TcpCfg,
) -> Result<(), Box<dyn Error>> {
    let mut i = 0;
    while i < options.len() {
        match options[i].as_str() {
            "--tcp" => *tcp = true,
            "--reliable" => {}
            "--tls" => {
                i += 1;
                cfg.tls = Some(
                    options
                        .get(i)
                        .ok_or("--tls needs a cover name")?
                        .clone(),
                );
                *tcp = true;
            }
            "--cover" => {
                i += 1;
                cfg.cover = Some(
                    options
                        .get(i)
                        .ok_or("--cover needs host:port")?
                        .clone(),
                );
                *tcp = true;
            }
            other if other.starts_with("--tls=") => {
                cfg.tls = Some(other.trim_start_matches("--tls=").into());
                *tcp = true;
            }
            other if other.starts_with("--cover=") => {
                cfg.cover = Some(other.trim_start_matches("--cover=").into());
                *tcp = true;
            }
            _ => return Err(USAGE.into()),
        }
        i += 1;
    }
    Ok(())
}

fn address(text: &str, listen: bool) -> Result<SocketAddr, Box<dyn Error>> {''')

open('/mnt/f/Proto/src/main.rs','w').write(src)
print('main ok')
