//! Short, session-local queues before sealing IP on Android. No traffic
//! inspection beyond the flow key, pacing, retransmission or second cwnd.
use std::collections::{HashMap, VecDeque};
use std::io;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

// Each packet is bounded by the TUN MTU (1280 on Android).
const PACKETS: usize = 96;
// Signal a bulk sender before a full queue causes consecutive drops.
const EARLY_THRESHOLD: usize = 32;
const BULK_BACKLOG: usize = 10;
const LARGE_PACKET: usize = 1000;
const SIGNAL_INTERVAL: Duration = Duration::from_millis(200);
// Only an unbroken backlog of at least half the queue may activate
// admission at the hard limit. Earlier signals do not reset this timer.
const PERSISTENT: Duration = Duration::from_millis(100);
pub(crate) const READ_BATCH: usize = 16;

// Monotonic totals, like TUN_FD_READ. No packet data or flow identifiers
// cross the JNI boundary. A full queue is not evidence of packet loss.
static WAIT_US: AtomicU64 = AtomicU64::new(0);
static DEQUEUED: AtomicU64 = AtomicU64::new(0);
static LEFT_ON_CLOSE: AtomicU64 = AtomicU64::new(0);
static TCP_ACKED: AtomicU64 = AtomicU64::new(0);
static SHED: AtomicU64 = AtomicU64::new(0);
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

/// Process counters, current full interval at index 8, all queue drops at 9.
/// Sample pairs for TCP_INFO are always from the same external socket.
pub fn android_upload_totals() -> [i64; 10] {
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
        SHED.load(Ordering::Relaxed) as i64,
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
    busy_since: Option<Instant>,
    cubic: Option<bool>,
    // At most one timestamp per nonempty flow. Retire it with the flow.
    signalled: HashMap<Flow, Instant>,
}

impl Upload {
    // A full queue can initially stop TUN reads. The timeout only changes
    // local poll eligibility. It does not send anything to the network.
    pub fn pause(&self, now: Instant) -> Option<Duration> {
        if self.packets < PACKETS {
            return None;
        }
        let age = now.saturating_duration_since(self.busy_since?);
        PERSISTENT.checked_sub(age).filter(|left| !left.is_zero())
    }

    // Make room for a shorter flow only when this improves the balance.
    // Always retain at least one packet of each active flow. No reordering
    // of the surviving packets, no second congestion window or retransmit.
    fn admit_at_capacity(&mut self, incoming: Flow) -> bool {
        let own = self.flows.get(&incoming).map_or(0, VecDeque::len);
        let Some(longest) = self.flows.values_mut().max_by_key(|q| q.len()) else {
            return false;
        };
        if longest.len() <= own + 1 {
            return false;
        }
        longest.pop_back();
        true
    }

    fn early_drop(&mut self, key: Flow, len: usize, now: Instant) -> bool {
        if self.cubic != Some(true) || self.packets < EARLY_THRESHOLD
            || key.protocol != 6 || len < LARGE_PACKET
            || self.flows.get(&key).is_none_or(|q| q.len() < BULK_BACKLOG)
            || self.signalled.get(&key).is_some_and(|last| now.duration_since(*last) < SIGNAL_INTERVAL)
        {
            return false;
        }
        self.signalled.insert(key, now);
        true
    }

    // Sample the effective algorithm once per session on first backlog.
    // An unsupported query, BBR or a vendor algorithm keeps the old policy.
    pub fn fill_from_tun(
        &mut self,
        fd: std::os::fd::RawFd,
        read: impl FnMut() -> io::Result<Option<Vec<u8>>>,
    ) -> io::Result<()> {
        self.cubic.get_or_insert_with(|| crate::stream::uses_cubic(fd));
        self.fill(read)
    }

    fn fill(&mut self, mut read: impl FnMut() -> io::Result<Option<Vec<u8>>>) -> io::Result<()> {
        let persistent = self.busy_since.is_some_and(|since| since.elapsed() >= PERSISTENT);
        let budget = if persistent { READ_BATCH } else { READ_BATCH.min(PACKETS - self.packets) };
        for _ in 0..budget {
            let Some(packet) = read()? else { break };
            let key = Flow::of(&packet);
            let full = self.packets == PACKETS;
            let queued = Instant::now();
            if !full && self.early_drop(key, packet.len(), queued) {
                SHED.fetch_add(1, Ordering::Relaxed);
                continue;
            }
            if full {
                SHED.fetch_add(1, Ordering::Relaxed);
                if !self.admit_at_capacity(key) {
                    continue;
                }
            }
            let queue = self.flows.entry(key).or_insert_with(|| std::mem::take(&mut self.spare));
            if queue.is_empty() {
                self.active.push_back(key);
            }
            queue.push_back(Pending { packet, queued });
            if !full {
                self.packets += 1;
                if self.packets == PACKETS / 2 {
                    self.busy_since = Some(queued);
                }
                if self.packets == PACKETS {
                    entered_full(queued);
                }
            }
        }
        Ok(())
    }

    pub fn pop(&mut self) -> Option<Vec<u8>> {
        let key = self.active.pop_front()?;
        let queue = self.flows.get_mut(&key).expect("active flow");
        let pending = queue.pop_front().expect("nonempty flow");
        if queue.is_empty() {
            self.signalled.remove(&key);
            self.spare = self.flows.remove(&key).expect("retiring active flow");
        } else {
            self.active.push_back(key);
        }
        let now = Instant::now();
        if self.packets == PACKETS {
            left_full();
        }
        self.packets -= 1;
        if self.packets < PACKETS / 2 {
            self.busy_since = None;
        }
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
        let mut p = vec![0; 128];
        p[0] = 0x45;
        p[9] = 6;
        p[20..22].copy_from_slice(&port.to_be_bytes());
        p[40] = seq;
        p
    }

    #[test]
    fn early_drop_is_local_to_a_backlogged_tcp_flow() {
        let mut upload = Upload::default();
        upload.cubic = Some(true);
        let mut large = packet(1, 200);
        large.resize(1280, 0);
        let key = Flow::of(&large);
        let mut input = (0..EARLY_THRESHOLD).map(|i| packet(1, i as u8));
        while upload.packets < EARLY_THRESHOLD {
            assert!(!upload.early_drop(key, large.len(), Instant::now()));
            upload.fill(|| Ok(input.next())).unwrap();
        }
        assert!(!upload.early_drop(key, LARGE_PACKET - 1, Instant::now()));
        assert!(!upload.early_drop(Flow::of(&packet(2, 0)), large.len(), Instant::now()));
        let mut next = Some(large);
        upload.fill(|| Ok(next.take())).unwrap();
        assert!(next.is_none());
        assert_eq!(upload.packets, EARLY_THRESHOLD);
        let at = upload.signalled[&key];
        assert!(!upload.early_drop(key, LARGE_PACKET, at + SIGNAL_INTERVAL / 2));
        assert!(upload.early_drop(key, LARGE_PACKET, at + SIGNAL_INTERVAL));
        for i in 0..EARLY_THRESHOLD {
            assert_eq!(upload.pop(), Some(packet(1, i as u8)));
        }
        assert!(upload.signalled.is_empty());
    }

    #[test]
    fn early_drop_spares_udp_and_small_tcp_backlogs() {
        let mut upload = Upload::default();
        upload.cubic = Some(true);
        let mut datagram = packet(1, 0);
        datagram[9] = 17;
        datagram.resize(1280, 0);
        while upload.packets < EARLY_THRESHOLD {
            upload.fill(|| Ok(Some(datagram.clone()))).unwrap();
        }
        let now = Instant::now();
        assert!(!upload.early_drop(Flow::of(&datagram), datagram.len(), now));
        let mut input = (0..BULK_BACKLOG - 1).map(|i| packet(2, i as u8));
        upload.fill(|| Ok(input.next())).unwrap();
        assert!(!upload.early_drop(Flow::of(&packet(2, 0)), LARGE_PACKET, now));
        assert!(upload.signalled.is_empty());
    }

    #[test]
    fn unavailable_algorithm_keeps_full_capacity_without_early_drops() {
        let mut upload = Upload::default();
        let mut large = packet(1, 0);
        large.resize(1280, 0);
        for _ in 0..PACKETS / READ_BATCH {
            upload.fill_from_tun(-1, || Ok(Some(large.clone()))).unwrap();
        }
        assert_eq!(upload.cubic, Some(false));
        assert_eq!(upload.packets, PACKETS);
        assert!(upload.signalled.is_empty());
    }

    #[test]
    fn short_flow_gets_a_turn_without_disturbing_bulk_fifo() {
        let mut upload = Upload::default();
        let mut bulk = (0..PACKETS).map(|i| packet(1, i as u8));
        while upload.packets < PACKETS {
            upload.fill(|| Ok(bulk.next())).unwrap();
        }
        upload.busy_since = Some(Instant::now() - PERSISTENT);
        let mut extra = [packet(1, 200), packet(2, 0), packet(2, 1)].into_iter();
        upload.fill(|| Ok(extra.next())).unwrap();
        assert_eq!(upload.packets, PACKETS);
        assert_eq!(upload.pop(), Some(packet(1, 0)));
        assert_eq!(upload.pop(), Some(packet(2, 0)));
        assert_eq!(upload.pop(), Some(packet(1, 1)));
        assert_eq!(upload.pop(), Some(packet(2, 1)));
        for i in 2..PACKETS - 2 {
            assert_eq!(upload.pop(), Some(packet(1, i as u8)));
        }
        assert!(upload.is_empty());
    }

    #[test]
    fn short_bursts_pause_and_rearm_after_the_backlog_drains() {
        let mut upload = Upload::default();
        for round in 0..2 {
            while upload.packets < PACKETS {
                upload.fill(|| Ok(Some(packet(1, round)))).unwrap();
            }
            let start = upload.busy_since.expect("queue crossed half capacity");
            assert_eq!(upload.pause(start), Some(PERSISTENT));
            assert_eq!(upload.pause(start + PERSISTENT / 2), Some(PERSISTENT / 2));
            assert_eq!(upload.pause(start + PERSISTENT), None);
            for _ in 0..PACKETS / 2 {
                assert!(upload.pop().is_some());
            }
            assert_eq!(upload.busy_since, Some(start));
            assert!(upload.pop().is_some());
            assert!(upload.busy_since.is_none());
            assert!(upload.pause(start).is_none());
        }
    }

    #[test]
    fn full_queue_limits_work_and_preserves_equal_shares() {
        let mut upload = Upload::default();
        let mut input = (0..PACKETS).map(|i| packet((i % 2) as u16, (i / 2) as u8));
        while upload.packets < PACKETS {
            upload.fill(|| Ok(input.next())).unwrap();
        }
        upload.busy_since = Some(Instant::now() - PERSISTENT);
        let mut reads = 0;
        upload.fill(|| {
            reads += 1;
            Ok(Some(packet(1, 255)))
        }).unwrap();
        assert_eq!(reads, READ_BATCH);
        for i in 0..PACKETS {
            assert_eq!(upload.pop(), Some(packet((i % 2) as u16, (i / 2) as u8)));
        }
        assert!(upload.is_empty());
    }

    #[test]
    fn many_flows_cannot_create_unbounded_state() {
        let mut upload = Upload::default();
        let mut input = (0..1024).map(|port| packet(port, 0));
        upload.fill(|| Ok(input.next())).unwrap();
        assert_eq!(upload.packets, READ_BATCH);
        while upload.packets < PACKETS {
            upload.fill(|| Ok(input.next())).unwrap();
        }
        assert_eq!(upload.packets, PACKETS);
        assert_eq!(input.len(), 1024 - PACKETS);
        upload.busy_since = Some(Instant::now() - PERSISTENT);
        assert_eq!(upload.flows.len(), PACKETS);
        upload.fill(|| Ok(input.next())).unwrap();
        assert_eq!(upload.flows.len(), PACKETS);
        for i in 0..PACKETS {
            assert_eq!(upload.pop(), Some(packet(i as u16, 0)));
        }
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
