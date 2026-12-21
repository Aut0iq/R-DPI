use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::io;
use std::time::{Duration, Instant};

use crate::wire::{Channel, Frame, Kind, MAX_PAD, MAX_WIRE};

const READY: [u8; 9] = [0, 0, 0, 0, 0, 0, 0, 0, 1];
const WINDOW: u64 = 8192;
const ACK_DELAY: Duration = Duration::from_millis(10);
const KEEPALIVE: Duration = Duration::from_secs(15);

struct Retry {
    kind: Kind,
    body: Vec<u8>,
    attempts: u8,
}

impl Retry {
    fn id(&self) -> u64 {
        u64::from_be_bytes(self.body[..8].try_into().unwrap())
    }
}

struct Flight {
    at: Instant,
    bytes: usize,
    retry: Option<Retry>,
}

struct Ack {
    base: u64,
    delay: Duration,
    ranges: Vec<(u64, u64)>,
}

impl Ack {
    fn parse(body: &[u8], next_pn: u64, next_id: u64) -> Option<Self> {
        let count = *body.get(12)? as usize;
        if !(1..=32).contains(&count) || body.len() != 13 + count * 16 {
            return None;
        }
        let base = u64::from_be_bytes(body[..8].try_into().ok()?);
        let micros = u32::from_be_bytes(body[8..12].try_into().ok()?);
        if base > next_id {
            return None;
        }
        let mut upper = next_pn;
        let mut ranges = Vec::with_capacity(count);
        for pair in body[13..].chunks_exact(16) {
            let lo = u64::from_be_bytes(pair[..8].try_into().ok()?);
            let hi = u64::from_be_bytes(pair[8..].try_into().ok()?);
            if lo > hi || hi >= upper {
                return None;
            }
            ranges.push((lo, hi));
            upper = lo;
        }
        Some(Self {
            base,
            delay: Duration::from_micros(micros.into()).min(ACK_DELAY),
            ranges,
        })
    }
}

pub struct Transport {
    end: Channel,
    client: bool,
    reliable: bool,
    pub ready: bool,
    pub failed: bool,
    ready_attempts: u8,
    next_id: u64,
    peer_base: u64,
    receive_base: u64,
    received_ids: BTreeSet<u64>,
    received_pns: BTreeSet<u64>,
    ack_due: Option<Instant>,
    pub ctrl_inbox: VecDeque<Vec<u8>>,
    largest_at: Instant,
    largest_ack: u64,
    sent: BTreeMap<u64, Flight>,
    retries: VecDeque<Retry>,
    in_flight: usize,
    cwnd: usize,
    ssthresh: usize,
    recovery_end: u64,
    srtt: Option<Duration>,
    latest_rtt: Duration,
    rttvar: Duration,
    next_send: Instant,
    probe_at: Instant,
    backoff: u32,
}

impl Transport {
    pub fn new(end: Channel, client: bool, reliable: bool) -> Self {
        let now = Instant::now();
        Self {
            end,
            client,
            reliable,
            ready: false,
            failed: false,
            ready_attempts: 0,
            next_id: u64::from(client), // C reserves reliable id 0 for READY.
            peer_base: 0,
            receive_base: 0,
            received_ids: BTreeSet::new(),
            received_pns: BTreeSet::new(),
            ack_due: None,
            ctrl_inbox: VecDeque::new(),
            largest_at: now,
            largest_ack: 0,
            sent: BTreeMap::new(),
            retries: VecDeque::new(),
            in_flight: 0,
            cwnd: 10 * MAX_WIRE,
            ssthresh: usize::MAX,
            recovery_end: 0,
            srtt: None,
            latest_rtt: Duration::from_millis(333),
            rttvar: Duration::from_micros(166_500),
            next_send: now,
            probe_at: now,
            backoff: 0,
        }
    }

    pub fn receive(
        &mut self,
        bytes: &[u8],
        now: Instant,
        deliver: impl FnOnce(&mut [u8]) -> io::Result<bool>,
    ) -> io::Result<bool> {
        let Some(Frame { kind, pn, mut body }) = self.end.open(bytes) else {
            return Ok(false);
        };
        match kind {
            Kind::Ctrl if !self.client && body == READY => {
                self.receive_base = self.receive_base.max(1);
                self.ready = true;
                self.probe_at = now + KEEPALIVE;
            }
            Kind::Ctrl if self.ready => {
                let id = u64::from_be_bytes(body[..8].try_into().unwrap());
                if id >= self.receive_base + WINDOW {
                    return Ok(false);
                }
                if id >= self.receive_base && !self.received_ids.contains(&id) {
                    self.ctrl_inbox.push_back(body[8..].to_vec());
                    self.received_ids.insert(id);
                    while self.received_ids.remove(&self.receive_base) {
                        self.receive_base += 1;
                    }
                }
            }
            Kind::Ack if self.ready || self.client => {
                let Some(ack) = Ack::parse(&body, self.end.next_pn(), self.next_id) else {
                    return Ok(false);
                };
                if !self.ready && ack.base != 1 {
                    return Ok(false);
                }
                self.ready = true;
                self.acknowledge(ack, now);
                return Ok(true);
            }
            Kind::Ip if self.ready => {
                if !deliver(&mut body)? {
                    return Ok(false);
                }
            }
            Kind::RelIp if self.ready => {
                let id = u64::from_be_bytes(body[..8].try_into().unwrap());
                if id >= self.receive_base + WINDOW {
                    return Ok(false);
                }
                if id >= self.receive_base && !self.received_ids.contains(&id) {
                    if !deliver(&mut body[8..])? {
                        return Ok(false);
                    }
                    self.received_ids.insert(id);
                    while self.received_ids.remove(&self.receive_base) {
                        self.receive_base += 1;
                    }
                }
            }
            Kind::Ping if self.ready => {}
            _ => return Ok(false),
        }
        let previous = self.received_pns.last().copied();
        if previous.is_none_or(|last| pn > last) {
            self.largest_at = now;
        }
        self.received_pns.insert(pn);
        if self.received_pns.len() > 128 {
            self.received_pns.pop_first();
        }
        if !matches!(kind, Kind::Ip) {
            let immediate = self.ack_due.is_some()
                || matches!(kind, Kind::Ctrl | Kind::Ping)
                || previous.is_some_and(|last| pn != last + 1);
            self.ack_due = Some(if immediate { now } else { now + ACK_DELAY });
        }
        Ok(true)
    }

    fn ack_body(&self, now: Instant) -> Vec<u8> {
        let mut out = self.receive_base.to_be_bytes().to_vec();
        let delay = now.duration_since(self.largest_at).min(ACK_DELAY);
        out.extend_from_slice(&(delay.as_micros() as u32).to_be_bytes());
        out.push(0);
        let mut numbers = self.received_pns.iter().rev().copied().peekable();
        while let Some(hi) = numbers.next() {
            let mut lo = hi;
            while numbers.peek().is_some_and(|n| *n + 1 == lo) {
                lo = numbers.next().unwrap();
            }
            out.extend_from_slice(&lo.to_be_bytes());
            out.extend_from_slice(&hi.to_be_bytes());
            out[12] += 1;
            if out[12] == 32 {
                break;
            }
        }
        out
    }

    fn acknowledge(&mut self, ack: Ack, now: Instant) {
        let largest = ack.ranges[0].1;
        let progress = largest > self.largest_ack;
        self.largest_ack = self.largest_ack.max(largest);
        self.peer_base = self.peer_base.max(ack.base);
        let mut credited = 0;
        for (lo, hi) in ack.ranges {
            // Only visit outstanding packets, even for extremely wide ranges.
            let done: Vec<_> = self.sent.range(lo..=hi).map(|(&pn, _)| pn).collect();
            for pn in done {
                let sent = self.sent.remove(&pn).unwrap();
                self.in_flight -= sent.bytes;
                if pn >= self.recovery_end {
                    credited += sent.bytes;
                }
                if pn == largest {
                    let sample = now
                        .duration_since(sent.at)
                        .saturating_sub(ack.delay)
                        .max(Duration::from_millis(1));
                    self.latest_rtt = sample;
                    if let Some(old) = self.srtt {
                        self.rttvar = (self.rttvar * 3 + old.abs_diff(sample)) / 4;
                        self.srtt = Some((old * 7 + sample) / 8);
                    } else {
                        self.srtt = Some(sample);
                        self.rttvar = sample / 2;
                    }
                }
            }
        }
        if credited > 0 {
            let growth = if self.cwnd < self.ssthresh {
                credited
            } else {
                (MAX_WIRE * credited / self.cwnd).max(1)
            };
            self.cwnd = (self.cwnd + growth).min(16 * 1024 * 1024);
        }
        if progress || credited > 0 || self.sent.is_empty() {
            self.backoff = 0;
            self.probe_at = now
                + if self.sent.is_empty() {
                    KEEPALIVE
                } else {
                    self.pto()
                };
        }
    }

    fn pto(&self) -> Duration {
        let rtt = self.srtt.unwrap_or(self.latest_rtt);
        (rtt + (self.rttvar * 4).max(Duration::from_millis(1)) + ACK_DELAY) * (1 << self.backoff)
    }

    fn loss_deadline(&self) -> Option<Instant> {
        let (&pn, flight) = self.sent.first_key_value()?;
        if pn >= self.largest_ack {
            return None;
        }
        let rtt = self.latest_rtt.max(self.srtt.unwrap_or_default());
        Some(if self.largest_ack - pn >= 3 {
            flight.at
        } else {
            flight.at + rtt * 9 / 8
        })
    }

    fn detect_loss(&mut self, now: Instant) {
        while self.loss_deadline().is_some_and(|at| at <= now) {
            let (pn, sent) = self.sent.pop_first().unwrap();
            self.in_flight -= sent.bytes;
            if pn >= self.recovery_end {
                self.ssthresh = (self.cwnd / 2).max(2 * MAX_WIRE);
                self.cwnd = self.ssthresh;
                self.recovery_end = self.end.next_pn();
            }
            if let Some(mut retry) = sent.retry {
                if retry.id() < self.peer_base {
                    continue;
                }
                if retry.attempts >= 5 {
                    self.failed = true;
                    return;
                }
                retry.attempts += 1;
                self.retries.push_back(retry);
            }
        }
    }

    fn has_credit(&self) -> bool {
        self.in_flight + MAX_WIRE <= self.cwnd && self.sent.len() < WINDOW as usize
    }

    pub fn can_read(&self, now: Instant) -> bool {
        self.ready
            && self.has_credit()
            && now >= self.next_send
            && self.retries.is_empty()
            && (!self.reliable || self.next_id < self.peer_base + WINDOW)
    }

    fn send_data(&mut self, data: Retry, now: Instant) -> Option<Vec<u8>> {
        let kind = data.kind;
        let reliable = self.reliable || kind == Kind::Ctrl;
        let pn = self.end.next_pn();
        let packet = self.end.seal(kind, &data.body)?;
        if !reliable {
            // shortcut: unreliable tunnels rely on inner TCP for congestion
            // control, upgrade if UDP-only traffic needs fairness
            return Some(packet);
        }
        // Cost reserve covers the outer shell at the largest padding profile,
        // so congestion accounting stays conservative under any --pad value.
        let bytes = packet.len() + 27 + MAX_PAD;
        if self.sent.is_empty() {
            self.probe_at = now + self.pto();
        }
        self.sent.insert(
            pn,
            Flight {
                at: now,
                bytes,
                retry: reliable.then_some(data),
            },
        );
        self.in_flight += bytes;
        if let Some(rtt) = self.srtt {
            let spacing = rtt.mul_f64(bytes as f64 / self.cwnd as f64);
            self.next_send = self.next_send.max(now - Duration::from_millis(1)) + spacing;
        }
        Some(packet)
    }

    pub fn ip(&mut self, mut packet: Vec<u8>, now: Instant) -> Option<Vec<u8>> {
        if !self.can_read(now) {
            return None;
        }
        if self.reliable {
            let mut body = self.next_id.to_be_bytes().to_vec();
            body.append(&mut packet);
            packet = body;
            self.next_id += 1;
        }
        let kind = if self.reliable { Kind::RelIp } else { Kind::Ip };
        self.send_data(
            Retry {
                kind,
                body: packet,
                attempts: 0,
            },
            now,
        )
    }

    // Reliable control message in the shared CTRL/REL_IP id space. DNS and
    // session management use this; delivery is at-most-once, order-free.
    pub fn ctrl(&mut self, command: &[u8], now: Instant) -> Option<Vec<u8>> {
        if !self.ready || !self.has_credit() || self.next_id >= self.peer_base + WINDOW {
            return None;
        }
        let mut body = self.next_id.to_be_bytes().to_vec();
        body.extend_from_slice(command);
        self.next_id += 1;
        self.send_data(
            Retry {
                kind: Kind::Ctrl,
                body,
                attempts: 0,
            },
            now,
        )
    }

    pub fn tick(&mut self, now: Instant) -> Option<Vec<u8>> {
        if !self.ready {
            if self.client && now >= self.probe_at {
                if self.ready_attempts >= 6 {
                    self.failed = true;
                    return None;
                }
                self.probe_at = now + Duration::from_millis(500 << self.ready_attempts.min(3));
                self.ready_attempts += 1;
                return self.end.seal(Kind::Ctrl, &READY);
            }
            return None;
        }
        self.detect_loss(now);
        if self.ack_due.is_some_and(|at| now >= at) {
            self.ack_due = None;
            return self.end.seal(Kind::Ack, &self.ack_body(now));
        }
        if self.has_credit() && now >= self.next_send {
            while let Some(retry) = self.retries.pop_front() {
                if retry.id() >= self.peer_base {
                    return self.send_data(retry, now);
                }
            }
        }
        if now >= self.probe_at {
            if self.sent.is_empty() {
                self.probe_at = now + KEEPALIVE;
            } else {
                self.backoff = (self.backoff + 1).min(4);
                self.probe_at = now + self.pto();
            }
            return self.end.seal(Kind::Ping, &[]);
        }
        None
    }

    pub fn wait(&self, now: Instant) -> Duration {
        let mut until = self.probe_at;
        if let Some(ack) = self.ack_due {
            until = until.min(ack);
        }
        if let Some(at) = self.loss_deadline() {
            until = until.min(at);
        }
        if self.ready && self.has_credit() && (self.next_send > now || !self.retries.is_empty()) {
            until = until.min(self.next_send);
        }
        until.saturating_duration_since(now)
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn ctrl_commands_roundtrip_reliably_in_order_of_arrival() {
        let (left, right) = test_endpoints();
        let mut c = Transport::new(left, true, true);
        let mut x = Transport::new(right, false, true);
        let start = std::time::Instant::now();
        // drive the handshake: READY then its ack
        let hello = c.tick(start).unwrap();
        assert!(x.receive(&hello, start, |_| unreachable!()).unwrap());
        let ack = x.tick(start).unwrap();
        assert!(c.receive(&ack, start, |_| unreachable!()).unwrap());
        assert!(c.ready && x.ready);
        let now = start + std::time::Duration::from_millis(5);
        let frame = c.ctrl(&[2, 0, 7, 1, 2, 3], now).unwrap();
        assert!(x.receive(&frame, now, |_| unreachable!()).unwrap());
        let got = x.ctrl_inbox.pop_front().unwrap();
        assert_eq!(got, vec![2, 0, 7, 1, 2, 3]);
        // duplicate delivery of the same reliable id is not surfaced twice
        assert!(x.receive(&frame, now, |_| unreachable!()).is_ok());
        assert!(x.ctrl_inbox.is_empty());
    }

    use super::*;
    use crate::wire::test_endpoints;

    #[test]
    fn lost_ready_ack_and_reordered_retries_do_not_duplicate_ip_delivery() {
        let (left, right) = test_endpoints();
        let mut c = Transport::new(left, true, true);
        let mut x = Transport::new(right, false, true);
        let start = Instant::now();
        let first = c.tick(start).unwrap();
        assert!(x.receive(&first, start, |_| unreachable!()).unwrap());
        let _lost_ack = x.tick(start).unwrap();
        assert!(!c.can_read(start));
        let now = start + Duration::from_secs(1);
        let repeated = c.tick(now).unwrap();
        assert_ne!(first, repeated);
        assert!(x.receive(&repeated, now, |_| unreachable!()).unwrap());
        let ack = x.tick(now).unwrap();
        assert!(c.receive(&ack, now, |_| unreachable!()).unwrap());
        let old = c.ip(vec![1; 20], now).unwrap();
        let new = c.ip(vec![2; 20], now).unwrap();
        let mut delivered = Vec::new();
        let mut accept = |ip: &mut [u8]| {
            delivered.push(ip[0]);
            Ok(true)
        };
        assert!(x.receive(&new, now, &mut accept).unwrap());
        let ack = x.tick(now).unwrap();
        assert!(
            c.receive(&ack, now + ACK_DELAY, |_| unreachable!())
                .unwrap()
        );
        let later = now + Duration::from_millis(100);
        let retry = c.tick(later).unwrap();
        assert_ne!(old, retry);
        assert!(x.receive(&retry, later, &mut accept).unwrap());
        assert!(x.receive(&old, later, &mut accept).unwrap());
        assert_eq!(delivered, [2, 1]);
        let ack = x.tick(later).unwrap();
        assert!(c.receive(&ack, later, |_| unreachable!()).unwrap());
        assert_eq!(c.in_flight, 0);
    }

    #[test]
    fn ack_cannot_advance_past_unsent_packets_or_messages() {
        let mut body = [0; 29];
        body[12] = 1;
        assert!(Ack::parse(&body, 0, 0).is_none());
        body[7] = 1;
        assert!(Ack::parse(&body, 1, 0).is_none());
        body[7] = 0;
        body[20] = 9;
        assert!(Ack::parse(&body, 1, 0).is_none());
    }
}
