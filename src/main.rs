use std::env;
use std::error::Error;
use std::net::{Ipv4Addr, SocketAddr};
use std::process::ExitCode;

mod node;
mod session;
mod transport;
mod tun;
mod wire;

const USAGE: &str = "\
R-DPI (Retarded-DPI) - Linux UDP VPN

proto init NEW_PRIVATE_DIRECTORY
proto r R_KEY LISTEN_IP:PORT X_IP:PORT
proto x X_KEY LISTEN_IP:PORT TUN CLIENT_IPV4 [--reliable]
proto c C_KEY R_IP:PORT TUN CLIENT_IPV4 [--reliable]";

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
        [role, file, bind, remote] if role == "r" => {
            let listen = address(bind, true)?;
            let exit = address(remote, false)?;
            if listen == exit {
                return Err("the relay cannot point to its own listener".into());
            }
            node::relay(listen, exit, session::load(b'r', file)?)?;
        }
        [role, file, addr, dev, ip, options @ ..] if role == "x" || role == "c" => {
            let reliable = match options {
                [] => false,
                [flag] if flag == "--reliable" => true,
                _ => return Err(USAGE.into()),
            };
            let peer = address(addr, role == "x")?;
            let client: Ipv4Addr = ip.parse()?;
            let keys = session::load(role.as_bytes()[0], file)?;
            let tun = tun::Tun::open(dev, client)?;
            if role == "x" {
                node::exit(peer, tun, keys, reliable)?;
            } else {
                node::client(peer, tun, keys, reliable)?;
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
