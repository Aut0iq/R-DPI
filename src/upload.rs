//! Short, session-local queues before sealing IP on Android. No traffic
//! inspection beyond the flow key, pacing, retransmission or second cwnd.
use std::collections::{HashMap, VecDeque};
use std::io;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

// Each packet is bounded by the TUN MTU (1280 on Android).
const PACKETS: usize = 96;
pub(crate) const READ_BATCH: usize = 16;

// Monotonic totals, like TUN_FD_READ. No packet data or flow identifiers
// cross the JNI boundary. A full queue is not evidence of packet loss.
static WAIT_US: AtomicU64 = AtomicU64::new(0);
static DEQUEUED: AtomicU64 = AtomicU64::new(0);
static LEFT_ON_CLOSE: AtomicU64 = AtomicU64::new(0);
static TCP_ACKED: AtomicU64 = AtomicU64::new(0);
static TCP_RETRANS: AtomicU64 = AtomicU64::new(0);
static TCP_SAMPLES: AtomicU64 = AtomicU64::new(0);

// Only transitions at the capacity boundary and the meter use this lock.
// Never hold it across poll, packet processing, a syscall on the socket or JNI.
// Android runs one VPN worker at a time, including across service restarts.
struct Pressure {
    events: u64,
    elapsed: Duration,
    started: Option<Instant>,
}

static PRESSURE: Mutex<Pressure> = Mutex::new(Pressure {
    events: 0,
    elapsed: Duration::ZERO,
    started: None,
});

fn entered_full(now: Instant) {
    let mut pressure = PRESSURE.lock().unwrap_or_else(|e| e.into_inner());
    pressure.events += 1;
    pressure.started = Some(now);
}

fn left_full() {
    let mut pressure = PRESSURE.lock().unwrap_or_else(|e| e.into_inner());
    if let Some(started) = pressure.started.take() {
        pressure.elapsed += started.elapsed();
    }
}

#[cfg(target_os = "android")]
pub(crate) fn account_tcp(acked: u64, retrans: u32) {
    TCP_ACKED.fetch_add(acked, Ordering::Relaxed);
    TCP_RETRANS.fetch_add(u64::from(retrans), Ordering::Relaxed);
    TCP_SAMPLES.fetch_add(1, Ordering::Relaxed);
}

/// Process counters followed by the age of the current full interval.
/// Sample pairs for TCP_INFO are always from the same external socket.
pub fn android_upload_totals() -> [i64; 9] {
    let (events, full, current) = {
        let pressure = PRESSURE.lock().unwrap_or_else(|e| e.into_inner());
        let current = pressure.started.map(|at| at.elapsed()).unwrap_or_default();
        (pressure.events, pressure.elapsed + current, current)
    };
    [
        events as i64,
        DEQUEUED.load(Ordering::Relaxed) as i64,
        WAIT_US.load(Ordering::Relaxed) as i64,
        LEFT_ON_CLOSE.load(Ordering::Relaxed) as i64,
        TCP_ACKED.load(Ordering::Relaxed) as i64,
        TCP_RETRANS.load(Ordering::Relaxed) as i64,
        TCP_SAMPLES.load(Ordering::Relaxed) as i64,
        full.as_micros() as i64,
        current.as_micros() as i64,
    ]
}

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
struct Flow {
    destination: std::net::IpAddr,
    protocol: u8,
    ports: Option<[u8; 4]>,
}

impl Flow {
    // Tun::read validated the IP header and fixed the local address.
    // Use the transport header after the supported IPv6 extension chain.
    fn of(ip: &[u8]) -> Self {
        let (destination, protocol, payload) = if ip[0] == 0x45 {
            let dst = <[u8; 4]>::try_from(&ip[16..20]).unwrap();
            (std::net::IpAddr::from(dst), ip[9], &ip[20..])
        } else {
            let dst = <[u8; 16]>::try_from(&ip[24..40]).unwrap();
            let (protocol, payload) = crate::tun::ipv6_payload(ip).unwrap_or((ip[6], &[]));
            (std::net::IpAddr::from(dst), protocol, payload)
        };
        let ports = if matches!(protocol, 6 | 17) {
            payload.first_chunk::<4>().copied()
        } else {
            None
        };
        Self { destination, protocol, ports }
    }
}

struct Pending {
    packet: Vec<u8>,
    queued: Instant,
}

#[derive(Default)]
pub(crate) struct Upload {
    active: VecDeque<Flow>,
    flows: HashMap<Flow, VecDeque<Pending>>,
    // Keep at most one empty allocation, never the packet bytes or flow key.
    spare: VecDeque<Pending>,
    packets: usize,
}

impl Upload {
    pub fn has_room(&self) -> bool {
        self.packets < PACKETS
    }

    // Reserve room before the read: a packet taken from TUN cannot be put
    // back. A bounded batch also lets the caller service cancel and TCP.
    pub fn fill(&mut self, mut read: impl FnMut() -> io::Result<Option<Vec<u8>>>) -> io::Result<()> {
        for _ in 0..READ_BATCH.min(PACKETS - self.packets) {
            let Some(packet) = read()? else { break };
            let key = Flow::of(&packet);
            let queue = self.flows.entry(key).or_insert_with(|| std::mem::take(&mut self.spare));
            if queue.is_empty() {
                self.active.push_back(key);
            }
            let queued = Instant::now();
            queue.push_back(Pending { packet, queued });
            self.packets += 1;
            if self.packets == PACKETS {
                entered_full(queued);
            }
        }
        Ok(())
    }

    pub fn pop(&mut self) -> Option<Vec<u8>> {
        let key = self.active.pop_front()?;
        let queue = self.flows.get_mut(&key).expect("active flow");
        let pending = queue.pop_front().expect("nonempty flow");
        if queue.is_empty() {
            self.spare = self.flows.remove(&key).expect("retiring active flow");
        } else {
            self.active.push_back(key);
        }
        let now = Instant::now();
        if self.packets == PACKETS {
            left_full();
        }
        self.packets -= 1;
        let wait = now.saturating_duration_since(pending.queued);
        WAIT_US.fetch_add(wait.as_micros() as u64, Ordering::Relaxed);
        DEQUEUED.fetch_add(1, Ordering::Relaxed);
        Some(pending.packet)
    }

    pub fn is_empty(&self) -> bool {
        self.packets == 0
    }
}

impl Drop for Upload {
    fn drop(&mut self) {
        if self.packets == PACKETS {
            left_full();
        }
        LEFT_ON_CLOSE.fetch_add(self.packets as u64, Ordering::Relaxed);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn packet(port: u16, seq: u8) -> Vec<u8> {
        let mut p = vec![0; 1280];
        p[0] = 0x45;
        p[9] = 6;
        p[20..22].copy_from_slice(&port.to_be_bytes());
        p[40] = seq;
        p
    }

    #[test]
    fn full_queue_stops_before_read_and_resumes_after_one_slot() {
        let mut upload = Upload::default();
        let mut next = 0;
        while upload.has_room() {
            upload.fill(|| {
                let ip = packet(1, next);
                next += 1;
                Ok(Some(ip))
            }).unwrap();
        }
        assert_eq!(usize::from(next), PACKETS);
        upload.fill(|| panic!("read from a full queue")).unwrap();
        assert_eq!(upload.pop(), Some(packet(1, 0)));
        let mut short = Some(packet(2, 0));
        upload.fill(|| Ok(Some(short.take().expect("only one free slot")))).unwrap();
        assert_eq!(upload.pop(), Some(packet(1, 1)));
        assert_eq!(upload.pop(), Some(packet(2, 0)));
        for i in 2..PACKETS {
            assert_eq!(upload.pop(), Some(packet(1, i as u8)));
        }
        assert!(upload.is_empty());
        assert!(upload.pop().is_none());
    }

    #[test]
    fn many_flows_cannot_create_unbounded_state() {
        let mut upload = Upload::default();
        let mut input = (0..1024).map(|port| packet(port, 0));
        upload.fill(|| Ok(input.next())).unwrap();
        assert_eq!(upload.packets, READ_BATCH);
        while upload.has_room() {
            upload.fill(|| Ok(input.next())).unwrap();
        }
        assert_eq!(upload.packets, PACKETS);
        assert_eq!(input.len(), 1024 - PACKETS);
        assert_eq!(upload.flows.len(), PACKETS);
        while upload.pop().is_some() {}
        assert!(upload.flows.is_empty());
        assert!(upload.active.is_empty());
    }

    #[test]
    fn ipv6_and_short_headers_are_safe() {
        let mut upload = Upload::default();
        let mut ip = vec![0; 40];
        ip[0] = 0x60;
        ip[6] = 17;
        let mut input = [ip.clone(), packet(1, 0)[..20].to_vec()].into_iter();
        upload.fill(|| Ok(input.next())).unwrap();
        assert_eq!(upload.pop(), Some(ip));
        assert_eq!(upload.pop(), Some(packet(1, 0)[..20].to_vec()));
        assert!(upload.is_empty());
    }

    #[test]
    fn ipv6_extensions_preserve_port_identity() {
        let mut plain = vec![0u8; 44];
        plain[0] = 0x60;
        plain[6] = 6;
        plain[40..].copy_from_slice(&[0x01, 0xbb, 0x10, 0x11]);
        let mut extended = plain.clone();
        extended[6] = 60;
        extended.splice(40..40, [6, 0, 0, 0, 0, 0, 0, 0]);
        assert!(Flow::of(&plain) == Flow::of(&extended));
        extended[50] = 0x20;
        assert!(Flow::of(&plain) != Flow::of(&extended));
        extended[40] = 44;
        assert!(crate::tun::ipv6_payload(&extended).is_none());
        extended[41] = 255;
        assert!(crate::tun::ipv6_payload(&extended).is_none());
    }

    #[test]
    fn read_failure_preserves_accepted_packets() {
        let mut upload = Upload::default();
        let mut first = true;
        let result = upload.fill(|| {
            if std::mem::take(&mut first) {
                Ok(Some(packet(1, 0)))
            } else {
                Err(io::Error::other("TUN unavailable"))
            }
        });
        assert!(result.is_err());
        assert_eq!(upload.pop(), Some(packet(1, 0)));
        assert!(upload.is_empty());
    }
}
