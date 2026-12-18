w = open('/mnt/f/Proto/src/wire.rs').read()

old1 = '''struct Direction {
    cipher: ChaCha20Poly1305,
    hp: Secret,
    layout: Secret,
    pad: Secret,
    prefix: [u8; 4],
    ad: Vec<u8>,
}'''
new1 = '''struct Direction {
    cipher: ChaCha20Poly1305,
    hp: Secret,
    layout: Secret,
    pad: Secret,
    jitter: Secret,
    prefix: [u8; 4],
    ad: Vec<u8>,
}'''
assert old1 in w
w = w.replace(old1, new1)

old2 = '''            hp: key(b"hp"),
            layout: key(b"layout"),
            pad: key(b"pad"),'''
new2 = '''            hp: key(b"hp"),
            layout: key(b"layout"),
            pad: key(b"pad"),
            jitter: key(b"jitter"),'''
assert old2 in w
w = w.replace(old2, new2)

old3 = '''pub struct Channel {
    tx: Direction,
    rx: Direction,
    end: bool,
    pad_max: usize,
    next: u64,
    replay: Replay,
}'''
new3 = '''pub struct Channel {
    tx: Direction,
    rx: Direction,
    end: bool,
    pad_max: usize,
    jitter_ms: u64,
    next: u64,
    replay: Replay,
}'''
assert old3 in w
w = w.replace(old3, new3)

old4 = '''        initiator: bool,
        end: bool,
        pad_max: usize,
    ) -> Self {'''
new4 = '''        initiator: bool,
        end: bool,
        pad_max: usize,
        jitter_ms: u64,
    ) -> Self {'''
assert old4 in w
w = w.replace(old4, new4)

old5 = '''            end,
            pad_max: pad_max.min(MAX_PAD),
            next: 0,'''
new5 = '''            end,
            pad_max: pad_max.min(MAX_PAD),
            jitter_ms,
            next: 0,'''
assert old5 in w
w = w.replace(old5, new5)

old6 = '''    pub fn pad_max(&self) -> usize {
        self.pad_max
    }'''
new6 = '''    pub fn pad_max(&self) -> usize {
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
    }'''
assert old6 in w
w = w.replace(old6, new6)
open('/mnt/f/Proto/src/wire.rs', 'w', newline='\n').write(w)

s = open('/mnt/f/Proto/src/session.rs').read()
old7 = '''    pub pad: usize,'''
assert old7 in s
s = s.replace(old7, '''    pub pad: usize,
    pub jitter: u64,''', 1)
old8 = '''            pad: crate::wire::PAD,'''
assert old8 in s
s = s.replace(old8, '''            pad: crate::wire::PAD,
            jitter: 0,''', 1)
old9 = '''            &genome, &self.ctx, hash, initiator, self.end, self.pad,
        ))'''
assert old9 in s
s = s.replace(old9, '''            &genome, &self.ctx, hash, initiator, self.end, self.pad, self.jitter,
        ))''')
open('/mnt/f/Proto/src/session.rs', 'w', newline='\n').write(s)
print('wire+session patched')
