//! Short, session-local queues before sealing IP on Android. No traffic
//! inspection beyond the flow key, pacing, retransmission or second cwnd.
use std::collections::{VecDeque, hash_map::RandomState};
use std::hash::BuildHasher;

// Each packet is bounded by the TUN MTU (1280 on Android).
const PACKETS: usize = 96;

#[derive(Default)]
pub(crate) struct Upload {
    hash: RandomState,
    flows: VecDeque<(u64, VecDeque<Vec<u8>>)>,
    packets: usize,
    pub dropped: u64,
}

impl Upload {
    // The local address is fixed by Tun::read. IPv6 extension chains share
    // a queue per destination. Hash collisions only reduce fairness.
    fn key(&self, ip: &[u8]) -> u64 {
        let (proto, dst, payload) = if ip[0] == 0x45 {
            (ip[9], &ip[16..20], &ip[20..])
        } else {
            (ip[6], &ip[24..40], &ip[40..])
        };
        let ports = if matches!(proto, 6 | 17) {
            payload.get(..4).unwrap_or_default()
        } else {
            &[]
        };
        self.hash.hash_one((proto, dst, ports))
    }

    pub fn push(&mut self, packet: Vec<u8>) {
        let key = self.key(&packet);
        if let Some((_, queue)) = self.flows.iter_mut().find(|f| f.0 == key) {
            queue.push_back(packet);
        } else {
            self.flows.push_back((key, VecDeque::from([packet])));
        }
        self.packets += 1;
        if self.packets > PACKETS {
            // Shed from the longest backlog. A new small flow shouldn't
            // time out just because a bulk sender filled the whole TUN.
            let (i, (_, queue)) = self
                .flows
                .iter_mut()
                .enumerate()
                .max_by_key(|(_, f)| f.1.len())
                .unwrap();
            queue.pop_back();
            if queue.is_empty() {
                self.flows.remove(i);
            }
            self.packets -= 1;
            self.dropped = self.dropped.saturating_add(1);
        }
    }

    pub fn pop(&mut self) -> Option<Vec<u8>> {
        let (key, mut queue) = self.flows.pop_front()?;
        let packet = queue.pop_front();
        if !queue.is_empty() {
            self.flows.push_back((key, queue));
        }
        self.packets -= 1;
        packet
    }

    pub fn is_empty(&self) -> bool {
        self.packets == 0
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
    fn short_request_gets_a_turn_without_reordering_bulk_data() {
        let mut upload = Upload::default();
        for i in 0..PACKETS {
            upload.push(packet(1, i as u8));
        }
        upload.push(packet(2, 0));
        assert_eq!(upload.dropped, 1);
        assert_eq!(upload.pop(), Some(packet(1, 0)));
        assert_eq!(upload.pop(), Some(packet(2, 0)));
        for i in 1..PACKETS - 1 {
            assert_eq!(upload.pop(), Some(packet(1, i as u8)));
        }
        assert!(upload.is_empty());
        assert!(upload.pop().is_none());
    }

    #[test]
    fn many_flows_cannot_create_unbounded_state() {
        let mut upload = Upload::default();
        for port in 0..1024 {
            upload.push(packet(port, 0));
        }
        assert_eq!(upload.packets, PACKETS);
        assert_eq!(upload.dropped as usize, 1024 - PACKETS);
        assert!(upload.flows.len() <= PACKETS);
        while upload.pop().is_some() {}
        assert!(upload.flows.is_empty());
    }

    #[test]
    fn ipv6_and_short_headers_are_safe() {
        let mut upload = Upload::default();
        let mut ip = vec![0; 40];
        ip[0] = 0x60;
        ip[6] = 17;
        upload.push(ip.clone());
        upload.push(packet(1, 0)[..20].to_vec());
        assert_eq!(upload.pop(), Some(ip));
        assert_eq!(upload.dropped, 0);
    }
}
