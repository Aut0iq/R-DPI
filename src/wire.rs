use chacha20poly1305::{ChaCha20Poly1305, KeyInit, aead::AeadInPlace};
use hkdf::Hkdf;
use hmac::{Hmac, Mac};
use sha2::Sha256;
use zeroize::Zeroizing;

pub const MTU: usize = 1358;
pub const MAX_WIRE: usize = 1452;
pub const PAD: usize = 32;
pub const MAX_PAD: usize = 64;
pub(crate) const OVERHEAD: usize = 27;

// Section 10: reserve the whole selected profile when configuring TUN.
// At runtime a reduced PMTU can still squeeze padding before dropping data.
pub fn udp_mtu(pad: usize, reliable: bool) -> usize {
    let extra = if reliable { 8 } else { 0 };
    MTU.min(MAX_WIRE.saturating_sub(2 * OVERHEAD + extra + pad.min(MAX_PAD)))
}
const WINDOW: usize = 32768;
const PN_LIMIT: u64 = 1 << 32;
pub type Secret = Zeroizing<[u8; 32]>;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u8)]
pub enum Kind {
    Relay = 1,
    Limit = 2,
    Ip = 3,
    RelIp = 4,
    Ctrl = 5,
    Ack = 6,
    Ping = 7,
}

pub struct Frame {
    pub kind: Kind,
    pub pn: u64,
    pub body: Vec<u8>,
}

pub fn random<const N: usize>() -> [u8; N] {
    let mut out = [0; N];
    getrandom::fill(&mut out).expect("OS randomness unavailable");
    out
}

pub fn encode(fields: &[&[u8]]) -> Vec<u8> {
    let mut out = Vec::new();
    for field in fields {
        out.extend_from_slice(&(field.len() as u16).to_be_bytes());
        out.extend_from_slice(field);
    }
    out
}

pub fn expand(root: &Hkdf<Sha256>, info: &[u8]) -> Secret {
    let mut key = Zeroizing::new([0; 32]);
    root.expand(info, key.as_mut())
        .expect("32-byte HKDF expansion");
    key
}

fn mac(key: &Secret, parts: &[&[u8]]) -> [u8; 32] {
    let mut h = <Hmac<Sha256> as Mac>::new_from_slice(key.as_ref()).expect("HMAC key");
    for part in parts {
        h.update(part);
    }
    h.finalize().into_bytes().into()
}

fn layout(key: &Secret, label: &[u8], size: usize) -> ([usize; 3], usize) {
    const ORDERS: [[usize; 3]; 6] = [
        [0, 1, 2],
        [0, 2, 1],
        [1, 0, 2],
        [1, 2, 0],
        [2, 0, 1],
        [2, 1, 0],
    ];
    let t = mac(key, &[label, &(size as u16).to_be_bytes()]);
    let index = u16::from_be_bytes([t[0], t[1]]) as usize % 6;
    let shift = u16::from_be_bytes([t[2], t[3]]) as usize % size;
    (ORDERS[index], shift)
}

pub fn pack(key: &Secret, label: &[u8], fields: [&[u8]; 3]) -> Vec<u8> {
    let size = fields.iter().map(|s| s.len()).sum();
    let (order, shift) = layout(key, label, size);
    let mut buf = Vec::with_capacity(size);
    for i in order {
        buf.extend_from_slice(fields[i]);
    }
    buf.rotate_left(shift);
    buf
}

pub fn unpack<'a>(
    key: &Secret,
    label: &[u8],
    data: &'a mut [u8],
    widths: [usize; 3],
) -> Option<[&'a [u8]; 3]> {
    if data.is_empty() || widths.iter().sum::<usize>() != data.len() {
        return None;
    }
    let (order, shift) = layout(key, label, data.len());
    data.rotate_right(shift);
    let mut fields = [&[][..]; 3];
    let mut pos = 0;
    for i in order {
        fields[i] = &data[pos..pos + widths[i]];
        pos += widths[i];
    }
    Some(fields)
}

struct Direction {
    cipher: ChaCha20Poly1305,
    hp: Secret,
    layout: Secret,
    pad: Secret,
    jitter: Secret,
    prefix: [u8; 4],
    ad: Vec<u8>,
}

impl Direction {
    fn new(genome: &Hkdf<Sha256>, ctx: &[u8], hash: &[u8], dir: &[u8]) -> Self {
        let key = |label: &[u8]| expand(genome, &encode(&[ctx, dir, label]));
        let mut prefix = [0; 4];
        prefix.copy_from_slice(&key(b"nonce")[..4]);
        Self {
            cipher: ChaCha20Poly1305::new((&*key(b"aead")).into()),
            hp: key(b"hp"),
            layout: key(b"layout"),
            pad: key(b"pad"),
            jitter: key(b"jitter"),
            prefix,
            ad: encode(&[ctx, hash, dir]),
        }
    }

    fn inputs(&self, pn: u64, n: usize) -> ([u8; 12], Vec<u8>) {
        let mut nonce = [0; 12];
        nonce[..4].copy_from_slice(&self.prefix);
        nonce[4..].copy_from_slice(&pn.to_be_bytes());
        let mut ad = self.ad.clone();
        ad.extend_from_slice(&2u16.to_be_bytes());
        ad.extend_from_slice(&(n as u16).to_be_bytes());
        ad.extend_from_slice(&8u16.to_be_bytes());
        ad.extend_from_slice(&pn.to_be_bytes());
        (nonce, ad)
    }

    fn mask(&self, tag: &[u8]) -> u64 {
        u64::from_be_bytes(mac(&self.hp, &[tag])[..8].try_into().unwrap())
    }
}

// Slot reuse is safe only after the old packet has fallen out of the window.
struct Replay {
    highest: u64,
    seen: Box<[u64]>,
}

impl Replay {
    fn permits(&self, pn: u64) -> bool {
        pn < PN_LIMIT
            && self.highest.saturating_sub(pn) < WINDOW as u64
            && self.seen[pn as usize % WINDOW] != pn
    }

    fn commit(&mut self, pn: u64) {
        self.highest = self.highest.max(pn);
        self.seen[pn as usize % WINDOW] = pn;
    }
}

pub struct Channel {
    tx: Direction,
    rx: Direction,
    end: bool,
    pad_max: usize,
    jitter_ms: u64,
    next: u64,
    replay: Replay,
}

impl Channel {
    pub fn new(
        genome: &Hkdf<Sha256>,
        ctx: &[u8],
        hash: &[u8],
        initiator: bool,
        end: bool,
        pad_max: usize,
        jitter_ms: u64,
    ) -> Self {
        let forward = Direction::new(genome, ctx, hash, b"i2r");
        let reverse = Direction::new(genome, ctx, hash, b"r2i");
        let (tx, rx) = if initiator {
            (forward, reverse)
        } else {
            (reverse, forward)
        };
        Self {
            tx,
            rx,
            end,
            pad_max: pad_max.min(MAX_PAD),
            jitter_ms,
            next: 0,
            replay: Replay {
                highest: 0,
                seen: vec![u64::MAX; WINDOW].into_boxed_slice(),
            },
        }
    }

    pub fn next_pn(&self) -> u64 {
        self.next
    }

    pub fn pad_max(&self) -> usize {
        self.pad_max
    }

    // Delay for the next outgoing frame in nanoseconds, in 0..=jitter_ms.
    // Deterministic per packet number: retransmissions of one frame share one
    // value while consecutive frames are independent.
    pub fn jitter_ns(&self) -> u64 {
        if self.jitter_ms == 0 {
            return 0;
        }
        let range = self.jitter_ms * 1_000_000 + 1;
        let draw = u64::from_be_bytes(
            mac(&self.tx.jitter, &[&self.next.to_be_bytes()])[..8]
                .try_into()
                .unwrap(),
        );
        draw % range
    }

    fn kind(&self, value: u8, len: usize) -> Option<Kind> {
        match (self.end, value) {
            (false, 1) if (OVERHEAD..=MAX_WIRE - OVERHEAD).contains(&len) => Some(Kind::Relay),
            (false, 2) if len == 2 => Some(Kind::Limit),
            (true, 3) if (20..=MTU).contains(&len) => Some(Kind::Ip),
            (true, 4) if (28..=MTU + 8).contains(&len) => Some(Kind::RelIp),
            (true, 5) if (9..=MTU).contains(&len) => Some(Kind::Ctrl),
            (true, 6) if (29..=525).contains(&len) => Some(Kind::Ack),
            (true, 7) if len == 0 => Some(Kind::Ping),
            _ => None,
        }
    }

    pub fn seal(&mut self, kind: Kind, body: &[u8]) -> Option<Vec<u8>> {
        self.seal_with_limit(kind, body, MAX_WIRE)
    }

    pub(crate) fn seal_with_limit(&mut self, kind: Kind, body: &[u8], limit: usize) -> Option<Vec<u8>> {
        self.kind(kind as u8, body.len())?;
        if self.next >= PN_LIMIT || OVERHEAD + body.len() > limit {
            return None;
        }
        let pn = self.next;
        self.next += 1;
        let mut padded;
        let mut tail = body;
        if !self.end && self.pad_max != 0 {
            let room = self.pad_max.min(limit.min(MAX_WIRE).saturating_sub(OVERHEAD + body.len()));
            let r = mac(&self.tx.pad, &[&self.tx.prefix, &pn.to_be_bytes()]);
            let n = u32::from_be_bytes(r[..4].try_into().unwrap()) as usize % (room + 1);
            if n > 0 {
                padded = Vec::with_capacity(body.len() + n);
                padded.extend_from_slice(body);
                padded.extend_from_slice(&random::<MAX_PAD>()[..n]);
                tail = &padded;
            }
        }
        let count = (body.len() as u16).to_be_bytes();
        let mut msg = pack(&self.tx.layout, b"in", [&[kind as u8], &count, tail]);
        let (nonce, ad) = self.tx.inputs(pn, msg.len() + 24);
        let tag = self
            .tx
            .cipher
            .encrypt_in_place_detached((&nonce).into(), &ad, &mut msg)
            .ok()?;
        let q = (pn ^ self.tx.mask(&tag)).to_be_bytes();
        Some(pack(&self.tx.layout, b"out", [&q, &msg, &tag]))
    }

    pub fn open(&mut self, wire: &[u8]) -> Option<Frame> {
        let n = wire.len();
        if !(OVERHEAD..=MAX_WIRE).contains(&n) {
            return None;
        }
        let mut buf = wire.to_vec();
        let [q, cipher, tag] = unpack(&self.rx.layout, b"out", &mut buf, [8, n - 24, 16])?;
        let pn = u64::from_be_bytes(q.try_into().ok()?) ^ self.rx.mask(tag);
        if !self.replay.permits(pn) {
            return None;
        }
        let (nonce, ad) = self.rx.inputs(pn, n);
        let mut msg = cipher.to_vec();
        self.rx
            .cipher
            .decrypt_in_place_detached((&nonce).into(), &ad, &mut msg, tag.into())
            .ok()?;
        let [kind, len, tail] = unpack(&self.rx.layout, b"in", &mut msg, [1, 2, n - OVERHEAD])?;
        let len = u16::from_be_bytes(len.try_into().ok()?) as usize;
        let pad = tail.len().checked_sub(len)?;
        // Padding is a sender-side profile choice: accept up to the largest
        // defined profile regardless of the local one, so mixed-profile
        // deployments do not silently drop each other's frames.
        if pad > if self.end { 0 } else { MAX_PAD } {
            return None;
        }
        let kind = self.kind(kind[0], len)?;
        self.replay.commit(pn);
        Some(Frame {
            kind,
            pn,
            body: tail[..len].to_vec(),
        })
    }
}

#[cfg(test)]
pub fn test_endpoints() -> (Channel, Channel) {
    let root = Hkdf::from_prk(&[7; 32]).unwrap();
    let channel = |init| Channel::new(&root, b"KAT", &[9; 32], init, true, PAD, 0);
    (channel(true), channel(false))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn profile_mtu_reserves_padding_and_reliable_id() {
        assert_eq!(super::udp_mtu(32, true), 1358);
        assert_eq!(super::udp_mtu(64, false), 1334);
        assert_eq!(super::udp_mtu(64, true), 1326);
        let (mut sender, _) = super::test_endpoints();
        let pn = sender.next_pn();
        assert!(sender.seal_with_limit(super::Kind::Ip, &[0; 20], 46).is_none());
        assert_eq!(sender.next_pn(), pn);
    }

    #[test]
    fn end_frame_matches_independent_chachapoly_vector() {
        let (mut tx, mut rx) = test_endpoints();
        let ip = [
            69, 0, 0, 20, 0, 0, 64, 0, 64, 17, 0, 0, 10, 77, 0, 2, 198, 51, 100, 2,
        ];
        // Python cryptography, G=07*32, h=09*32, ctx=KAT, i2r, pn=0.
        let expected = [
            252, 98, 39, 231, 1, 243, 58, 33, 29, 131, 70, 11, 233, 210, 156, 208, 111, 196, 26,
            57, 58, 167, 131, 164, 33, 205, 210, 0, 78, 89, 190, 115, 152, 32, 230, 119, 144, 99,
            199, 91, 89, 136, 114, 111, 66, 189, 75,
        ];
        assert_eq!(tx.seal(Kind::Ip, &ip).unwrap(), expected);
        assert_eq!(rx.open(&expected).unwrap().body, ip);
    }

    #[test]
    fn jitter_is_bounded_deterministic_per_pn_and_off_at_zero() {
        let root = Hkdf::from_prk(&[4; 32]).unwrap();
        let mut ch = Channel::new(&root, b"KAT", &[7; 32], true, false, 0, 2);
        let first = ch.jitter_ns();
        assert!(first <= 2_000_000);
        // Same packet number, same value.
        assert_eq!(first, ch.jitter_ns());
        // Consume the packet number: values may differ but stay in range.
        ch.seal(Kind::Relay, &[1; 40]).unwrap();
        for _ in 0..200 {
            assert!(ch.jitter_ns() <= 2_000_000);
            ch.seal(Kind::Relay, &[1; 40]).unwrap();
        }
        // Jitter zero means no delay ever.
        let calm = Channel::new(&root, b"KAT", &[7; 32], true, false, 0, 0);
        assert_eq!(calm.jitter_ns(), 0);
    }

    #[test]
    fn padding_profiles_and_cross_profile_acceptance() {
        let root = Hkdf::from_prk(&[3; 32]).unwrap();
        let leg = |init, pad| Channel::new(&root, b"KAT", &[8; 32], init, false, pad, 0);
        let body = vec![7; 100];
        // Control profile: no padding, one constant wire size.
        let mut zero_tx = leg(true, 0);
        let bare = zero_tx.seal(Kind::Relay, &body).unwrap();
        assert_eq!(bare.len(), 27 + 100);
        assert_eq!(zero_tx.seal(Kind::Relay, &body).unwrap().len(), bare.len());
        // Max profile: sizes vary within the padded range, never exceed it.
        let mut wide_tx = leg(true, 64);
        let sizes: Vec<usize> = (0..32)
            .map(|_| wide_tx.seal(Kind::Relay, &body).unwrap().len())
            .collect();
        assert!(sizes.iter().all(|&n| (127..=127 + 64).contains(&n)));
        assert!(sizes.iter().collect::<std::collections::BTreeSet<_>>().len() > 1);
        // Frames of the largest profile open on a zero-profile receiver.
        let mut zero_rx = leg(false, 0);
        for n in 0..8 {
            let frame = wide_tx.seal(Kind::Relay, &body).unwrap();
            assert_eq!(zero_rx.open(&frame).unwrap().body, body, "frame {n}");
        }
    }

    #[test]
    fn tampering_never_moves_window_and_replays_are_rejected() {
        let (mut tx, mut rx) = test_endpoints();
        let first = tx.seal(Kind::Ping, &[]).unwrap();
        let second = tx.seal(Kind::Ping, &[]).unwrap();
        let old = tx.seal(Kind::Ping, &[]).unwrap();
        tx.next = WINDOW as u64 + 2;
        let far = tx.seal(Kind::Ping, &[]).unwrap();
        for i in 0..far.len() {
            let mut changed = far.clone();
            changed[i] ^= 1;
            assert!(rx.open(&changed).is_none());
        }
        assert!(tx.open(&first).is_none());
        assert!(rx.open(&second).is_some());
        assert!(rx.open(&first).is_some());
        assert!(rx.open(&first).is_none());
        assert!(rx.open(&far).is_some());
        assert!(rx.open(&old).is_none());
        tx.next = PN_LIMIT;
        assert!(tx.seal(Kind::Ping, &[]).is_none());
    }
}
