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

fn checksum(data: &[u8]) -> u16 {
    let mut sum = 0u32;
    for pair in data.chunks(2) {
        sum += u16::from_be_bytes([pair[0], *pair.get(1).unwrap_or(&0)]) as u32;
    }
    while sum >> 16 != 0 {
        sum = (sum & 0xffff) + (sum >> 16);
    }
    !(sum as u16)
}

// A locally forged RFC 1191 Fragmentation Needed quoting the dropped packet.
// The source is the packet's own destination: the ICMP then passes the same
// ingress validation as any other packet arriving from the tunnel, and inner
// TCP only validates the quoted header anyway.
pub fn fragmentation_needed(dropped: &[u8], mtu: usize) -> Option<Vec<u8>> {
    if dropped.len() < 28 || dropped[0] != 0x45 || !(576..=MTU).contains(&mtu) {
        return None;
    }
    let quote = &dropped[..28];
    let total = 20 + 8 + quote.len();
    let mut out = vec![0u8; total];
    out[0] = 0x45;
    out[2..4].copy_from_slice(&(total as u16).to_be_bytes());
    out[8] = 64;
    out[9] = 1;
    out[12..16].copy_from_slice(&dropped[16..20]);
    out[16..20].copy_from_slice(&dropped[12..16]);
    let ip_sum = checksum(&out[..20]);
    out[10..12].copy_from_slice(&ip_sum.to_be_bytes());
    out[20] = 3;
    out[21] = 4;
    out[26..28].copy_from_slice(&(mtu as u16).to_be_bytes());
    out[28..].copy_from_slice(quote);
    let icmp_sum = checksum(&out[20..]);
    out[22..24].copy_from_slice(&icmp_sum.to_be_bytes());
    Some(out)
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
    fn fragmentation_needed_is_valid_and_passes_ingress_validation() {
        let client = Ipv4Addr::new(10, 77, 0, 2);
        // A dropped client packet: TCP to a public host, full tunnel size.
        let mut inner = vec![0u8; 1358];
        inner[0] = 0x45;
        inner[2..4].copy_from_slice(&1358u16.to_be_bytes());
        inner[9] = 6;
        inner[12..16].copy_from_slice(&client.octets());
        inner[16..20].copy_from_slice(&[198, 51, 100, 2]);
        let ptb = fragmentation_needed(&inner, 1300).unwrap();
        // Structure: IPv4 + ICMP type 3 code 4 + mtu + quote of header and 8 bytes.
        assert_eq!(ptb.len(), 20 + 8 + 28);
        assert_eq!(ptb[9], 1);
        assert_eq!(ptb[20], 3);
        assert_eq!(ptb[21], 4);
        assert_eq!(u16::from_be_bytes([ptb[26], ptb[27]]), 1300);
        assert_eq!(&ptb[28..], &inner[..28]);
        // Both checksums verify: summing a valid checksummed block yields zero.
        assert_eq!(checksum(&ptb[..20]), 0);
        assert_eq!(checksum(&ptb[20..]), 0);
        // Arriving from the tunnel it must pass the same validation as traffic.
        assert!(allowed(&ptb, client, false));
        // Rejects undersized input and out-of-range MTU.
        assert!(fragmentation_needed(&inner[..20], 1300).is_none());
        assert!(fragmentation_needed(&inner, 100).is_none());
    }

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
