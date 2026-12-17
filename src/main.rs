use std::env;
use std::error::Error;
use std::net::{Ipv4Addr, SocketAddr};
use std::process::ExitCode;

use rdpi::{node, session, tcpnode, tun};

const USAGE: &str = "\
R-DPI (Retarded-DPI) - Linux cascade VPN

proto init NEW_PRIVATE_DIRECTORY
proto r R_KEY LISTEN_IP:PORT X_IP:PORT
proto x X_KEY LISTEN_IP:PORT TUN CLIENT_IPV4 [--reliable]
proto c C_KEY R_IP:PORT TUN CLIENT_IPV4 [--reliable]

proto r|x|c ... --tcp   use the TCP transport instead of UDP";

fn address(text: &str, listen: bool) -> Result<SocketAddr, Box<dyn Error>> {
    let addr: SocketAddr = text.parse()?;
    if addr.port() == 0 || addr.ip().is_multicast() || (!listen && addr.ip().is_unspecified()) {
        return Err("expected a unicast IP and a nonzero port".into());
    }
    Ok(addr)
}

fn run() -> Result<(), Box<dyn Error>> {
    let args: Vec<String> = env::args().skip(1).collect();
    match args.as_slice() {
        [cmd] if cmd == "--help" || cmd == "-h" => println!("{USAGE}"),
        [cmd, dir] if cmd == "init" => session::generate(dir)?,
        [role, file, bind, remote, options @ ..] if role == "r" => {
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
        }
        [role, file, addr, dev, ip, options @ ..] if role == "x" || role == "c" => {
            let (mut reliable, mut tcp) = (false, false);
            for flag in options {
                match flag.as_str() {
                    "--reliable" => reliable = true,
                    "--tcp" => tcp = true,
                    _ => return Err(USAGE.into()),
                }
            }
            let peer = address(addr, role == "x")?;
            let client: Ipv4Addr = ip.parse()?;
            let keys = session::load(role.as_bytes()[0], file)?;
            let tun = tun::Tun::open(dev, client)?;
            match (role.as_str(), tcp) {
                ("x", false) => node::exit(peer, tun, keys, reliable)?,
                ("x", true) => tcpnode::exit(peer, tun, keys)?,
                ("c", false) => node::client(peer, tun, keys, reliable)?,
                ("c", true) => tcpnode::client(peer, tun, keys)?,
                _ => unreachable!(),
            }
        }
        _ => return Err(USAGE.into()),
    }
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("R-DPI: {error}");
            ExitCode::FAILURE
        }
    }
}
