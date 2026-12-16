#[cfg(target_os = "linux")]
use std::ffi::CString;
use std::fs::File;
#[cfg(target_os = "linux")]
use std::fs::{self, OpenOptions};
use std::io::{self, Read, Write};
use std::net::Ipv4Addr;
use std::os::fd::{AsRawFd, RawFd};
#[cfg(target_os = "linux")]
use std::os::unix::fs::OpenOptionsExt;

use crate::wire::MTU;

pub struct Tun {
    file: File,
    client: Ipv4Addr,
}

impl Tun {
    pub fn attached(file: File, client: Ipv4Addr) -> io::Result<Self> {
        if !client.is_private() {
            return Err(io::Error::other("expected a private client IPv4"));
        }
        Ok(Self { file, client })
    }

    #[cfg(target_os = "linux")]
    pub fn open(name: &str, client: Ipv4Addr) -> io::Result<Self> {
        if !client.is_private()
            || name.is_empty()
            || name.len() >= libc::IFNAMSIZ
            || !name
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"_-.".contains(&b))
        {
            return Err(io::Error::other(
                "expected an interface name and a private client IPv4",
            ));
        }
        let c_name = CString::new(name)?;
        // Attach only to a preconfigured device. Never create routes or change forwarding.
        if unsafe { libc::if_nametoindex(c_name.as_ptr()) } == 0 {
            return Err(io::Error::other(
                "TUN does not exist; create it before starting proto",
            ));
        }
        let mtu = fs::read_to_string(format!("/sys/class/net/{name}/mtu"))?;
        if !matches!(mtu.trim().parse::<usize>(), Ok(576..=MTU)) {
            return Err(io::Error::other(format!("set the TUN MTU to 576..={MTU}")));
        }
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .custom_flags(libc::O_NONBLOCK)
            .open("/dev/net/tun")?;
        // Linux expects a zero-padded struct ifreq with IFF_NO_PI for raw IP packets.
        let mut req: libc::ifreq = unsafe { std::mem::zeroed() };
        for (dest, byte) in req.ifr_name.iter_mut().zip(name.bytes()) {
            *dest = byte as libc::c_char;
        }
        req.ifr_ifru.ifru_flags = (libc::IFF_TUN | libc::IFF_NO_PI) as libc::c_short;
        if unsafe { libc::ioctl(file.as_raw_fd(), libc::TUNSETIFF as _, &mut req) } < 0 {
            return Err(io::Error::last_os_error());
        }
        Self::attached(file, client)
    }

    pub fn fd(&self) -> RawFd {
        self.file.as_raw_fd()
    }

    pub fn read(&self, from_client: bool) -> io::Result<Option<Vec<u8>>> {
        let mut packet = [0u8; MTU + 1];
        match (&self.file).read(&mut packet) {
            Ok(n) if allowed(&packet[..n], self.client, from_client) => {
                Ok(Some(packet[..n].to_vec()))
            }
            Ok(_) => Ok(None),
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => Ok(None),
            Err(e) => Err(e),
        }
    }

    pub fn deliver(&self, packet: &[u8], from_client: bool) -> io::Result<bool> {
        if !allowed(packet, self.client, from_client) {
            return Ok(false);
        }
        match (&self.file).write(packet) {
            Ok(n) => Ok(n == packet.len()),
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => Ok(false),
            Err(e) => Err(e),
        }
    }
}

fn allowed(packet: &[u8], client: Ipv4Addr, from_client: bool) -> bool {
    if !(20..=MTU).contains(&packet.len())
        || packet[0] != 0x45
        || usize::from(u16::from_be_bytes([packet[2], packet[3]])) != packet.len()
        || u16::from_be_bytes([packet[6], packet[7]]) & !0x4000 != 0
    {
        return false;
    }
    let ip = |offset| {
        Ipv4Addr::new(
            packet[offset],
            packet[offset + 1],
            packet[offset + 2],
            packet[offset + 3],
        )
    };
    let (inside, outside) = if from_client {
        (ip(12), ip(16))
    } else {
        (ip(16), ip(12))
    };
    inside == client
        && !outside.is_private()
        && !outside.is_loopback()
        && !outside.is_link_local()
        && !matches!(
            outside.octets(),
            [0, ..] | [100, 64..=127, ..] | [224..=255, ..]
        )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn refuses_spoofed_sources_internal_destinations_and_fragments() {
        let client = Ipv4Addr::new(10, 77, 0, 2);
        let mut p = [0; 20];
        p[0] = 0x45;
        p[3] = 20;
        p[12..16].copy_from_slice(&client.octets());
        p[16..20].copy_from_slice(&[198, 51, 100, 2]);
        assert!(allowed(&p, client, true));
        assert!(!allowed(&p, client, false));
        p[6] = 0x20;
        assert!(!allowed(&p, client, true));
        p[6] = 0;
        p[15] = 3;
        assert!(!allowed(&p, client, true));
        p[15] = 2;
        p[16..20].copy_from_slice(&[169, 254, 169, 254]);
        assert!(!allowed(&p, client, true));
    }
}
