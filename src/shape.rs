// TLS 1.3 outer shape for stream transports. Passive DPI sees a plausible
// TLS session: a structurally valid ClientHello with a real SNI, a server
// flight, then application-data records. Everything after the hello flight is
// encrypted noise either way, so the camouflage adds record headers around
// the existing frame stream without touching it. This is disguise, not TLS:
// no cryptography lives here, active probing is the probe relay's problem.

use std::io;

// Both hello flights are fixed-length blobs so the receiver can skip exactly
// that many bytes before record parsing; contents are random per connection.
pub const CLIENT_HELLO_LEN: usize = 512;
pub const SERVER_HELLO_LEN: usize = 160;

fn rand(buf: &mut [u8]) {
    use std::time::{SystemTime, UNIX_EPOCH};
    // xorshift over time and address entropy; the bytes only need to look
    // random to a DPI box, not to be unpredictable.
    let mut x = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.subsec_nanos() as u64 ^ d.as_secs())
        .unwrap_or(0x9e3779b97f4a7c15)
        ^ (buf.as_ptr() as usize as u64);
    for b in buf.iter_mut() {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        *b = x as u8;
    }
}

// A structurally valid TLS 1.3 ClientHello carrying the cover SNI. Layout
// follows RFC 8446 closely enough for DPI parsers: legacy version, random,
// session id, browser-like cipher suites, and the extensions every modern
// client sends.
pub fn client_hello(sni: &str) -> Vec<u8> {
    let mut body = Vec::new();
    body.extend([0x03, 0x03]); // legacy_version
    let mut rnd = [0u8; 32];
    rand(&mut rnd);
    body.extend(rnd);
    body.push(32); // session id echo length
    let mut sid = [0u8; 32];
    rand(&mut sid);
    body.extend(sid);
    // cipher suites: TLS 1.3 trio first, then common TLS 1.2 picks
    let suites: [u8; 20] = [
        0x13, 0x01, 0x13, 0x02, 0x13, 0x03, 0xc0, 0x2b, 0xc0, 0x2f, 0xc0, 0x2c, 0xc0, 0x30, 0xcc,
        0xa9, 0xcc, 0xa8, 0x00, 0xff,
    ];
    body.extend((suites.len() as u16).to_be_bytes());
    body.extend(suites);
    body.extend([0x01, 0x00]); // null compression

    let mut ext = Vec::new();
    // server_name
    let sni_b = sni.as_bytes();
    let mut sn = Vec::new();
    sn.extend(((sni_b.len() + 3) as u16).to_be_bytes());
    sn.push(0); // host_name type
    sn.extend((sni_b.len() as u16).to_be_bytes());
    sn.extend(sni_b);
    ext.extend([0x00, 0x00]);
    ext.extend((sn.len() as u16).to_be_bytes());
    ext.extend(sn);
    // supported_versions: TLS 1.3 + 1.2
    ext.extend([0x00, 0x2b, 0x00, 0x05, 0x04, 0x03, 0x04, 0x03, 0x03]);
    // supported_groups: x25519, secp256r1, secp384r1
    ext.extend([0x00, 0x0a, 0x00, 0x06, 0x00, 0x04, 0x00, 0x1d, 0x00, 0x17, 0x00, 0x18]);
    // key_share: x25519 with a random 32-byte public key
    let mut ks = Vec::new();
    ks.extend([0x00, 0x1d, 0x00, 0x20]);
    let mut key = [0u8; 32];
    rand(&mut key);
    ks.extend(key);
    ext.extend([0x00, 0x33]);
    ext.extend(((ks.len() + 2) as u16).to_be_bytes());
    ext.extend((ks.len() as u16).to_be_bytes());
    ext.extend(ks);
    // signature_algorithms
    ext.extend([
        0x00, 0x0d, 0x00, 0x0e, 0x00, 0x0c, 0x04, 0x03, 0x05, 0x03, 0x06, 0x03, 0x08, 0x04, 0x08,
        0x05, 0x08, 0x06,
    ]);
    // ALPN: h2, http/1.1
    ext.extend([
        0x00, 0x10, 0x00, 0x0e, 0x00, 0x0c, 0x02, 0x68, 0x32, 0x08, 0x68, 0x74, 0x74, 0x70, 0x2f,
        0x31, 0x2e, 0x31,
    ]);
    // psk_key_exchange_modes: psk-dhe
    ext.extend([0x00, 0x2d, 0x00, 0x02, 0x01, 0x01]);

    // pad inside the record via the padding extension so the wire stays a
    // single well-formed record of exactly CLIENT_HELLO_LEN bytes
    let base = 5 + 4 + body.len() + 2 + ext.len();
    let pad_ext_len = CLIENT_HELLO_LEN.saturating_sub(base);
    if pad_ext_len >= 4 {
        ext.extend([0x00, 0x15]);
        ext.extend(((pad_ext_len - 4) as u16).to_be_bytes());
        ext.extend(vec![0u8; pad_ext_len - 4]);
    }

    body.extend((ext.len() as u16).to_be_bytes());
    body.extend(&ext);

    let mut rec = Vec::new();
    rec.extend([0x16, 0x03, 0x01]);
    rec.extend(((body.len() + 4) as u16).to_be_bytes());
    rec.push(0x01); // ClientHello
    rec.extend((body.len() as u32).to_be_bytes()[1..].iter().copied());
    rec.extend(&body);
    rec.resize(CLIENT_HELLO_LEN, 0);
    rec.truncate(CLIENT_HELLO_LEN);
    rec
}

// Server flight: ServerHello plus the compatibility CCS a real TLS 1.3
// server sends before encrypted handshake records.
pub fn server_hello() -> Vec<u8> {
    let mut body = Vec::new();
    body.extend([0x03, 0x03]);
    let mut rnd = [0u8; 32];
    rand(&mut rnd);
    body.extend(rnd);
    body.push(32);
    let mut sid = [0u8; 32];
    rand(&mut sid);
    body.extend(sid);
    body.extend([0x13, 0x01]); // TLS_AES_128_GCM_SHA256
    body.push(0); // null compression
    // extensions: supported_versions + key_share
    let mut ext = Vec::new();
    ext.extend([0x00, 0x2b, 0x00, 0x02, 0x03, 0x04]);
    let mut ks = Vec::new();
    ks.extend([0x00, 0x1d, 0x00, 0x20]);
    let mut key = [0u8; 32];
    rand(&mut key);
    ks.extend(key);
    ext.extend([0x00, 0x33]);
    ext.extend((ks.len() as u16).to_be_bytes());
    ext.extend(ks);
    let base = 5 + 4 + body.len() + 2 + ext.len() + 6; // +6 for the CCS record
    let pad_ext_len = SERVER_HELLO_LEN.saturating_sub(base);
    if pad_ext_len >= 4 {
        ext.extend([0x00, 0x15]);
        ext.extend(((pad_ext_len - 4) as u16).to_be_bytes());
        ext.extend(vec![0u8; pad_ext_len - 4]);
    }

    body.extend((ext.len() as u16).to_be_bytes());
    body.extend(&ext);

    let mut rec = Vec::new();
    rec.extend([0x16, 0x03, 0x03]);
    rec.extend(((body.len() + 4) as u16).to_be_bytes());
    rec.push(0x02); // ServerHello
    rec.extend((body.len() as u32).to_be_bytes()[1..].iter().copied());
    rec.extend(&body);
    // change cipher spec compatibility record
    rec.extend([0x14, 0x03, 0x03, 0x00, 0x01, 0x01]);
    rec.resize(SERVER_HELLO_LEN, 0);
    rec.truncate(SERVER_HELLO_LEN);
    rec
}

// One application-data record around payload bytes.
pub fn wrap_record(payload: &[u8]) -> impl Iterator<Item = u8> + use<'_> {
    let len = payload.len() as u16;
    [0x17, 0x03, 0x03]
        .into_iter()
        .chain(len.to_be_bytes())
        .chain(payload.iter().copied())
}

pub fn valid_record_header(header: &[u8; 5]) -> io::Result<usize> {
    if header[0] != 0x17 {
        return Err(io::Error::other("not a TLS data record"));
    }
    let len = u16::from_be_bytes([header[3], header[4]]) as usize;
    if len == 0 || len > 16640 {
        return Err(io::Error::other("bad TLS record length"));
    }
    Ok(len)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hello_lengths_fixed() {
        assert_eq!(client_hello("www.microsoft.com").len(), CLIENT_HELLO_LEN);
        assert_eq!(server_hello().len(), SERVER_HELLO_LEN);
    }

    #[test]
    fn client_hello_carries_sni() {
        let h = client_hello("example.org");
        let needle = b"example.org";
        assert!(h.windows(needle.len()).any(|w| w == needle));
        assert_eq!(h[0], 0x16);
    }
}
