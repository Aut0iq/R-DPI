//! Bound only unsent TCP data. The kernel owns the congestion window, loss
//! recovery and in-flight bytes. State belongs to one socket, not to a profile.
use std::os::fd::RawFd;
use std::time::{Duration, Instant};

const SAMPLE: Duration = Duration::from_millis(250);
const MIN: usize = 8 * 1024;
const MAX: usize = 64 * 1024;

#[derive(Clone, Copy, Default)]
struct Stats {
    acked: u64,
    retrans: u32,
    rtt_us: u32,
    min_rtt_us: u32,
}

impl Stats {
    // Linux and Android share the append-only UAPI struct tcp_info. Some
    // Android libc bindings expose only its older prefix. Check returned size
    // before reading tcpi_bytes_acked and the optional tcpi_min_rtt.
    fn read(fd: RawFd) -> Option<Self> {
        let mut words = [0u32; 38];
        let mut len = std::mem::size_of_val(&words) as libc::socklen_t;
        let rc = unsafe {
            libc::getsockopt(
                fd,
                libc::IPPROTO_TCP,
                libc::TCP_INFO,
                words.as_mut_ptr().cast(),
                &mut len,
            )
        };
        if rc != 0 || len < 128 || words[17] == 0 {
            return None;
        }
        let mut bytes = [0; 8];
        bytes[..4].copy_from_slice(&words[30].to_ne_bytes());
        bytes[4..].copy_from_slice(&words[31].to_ne_bytes());
        Some(Self {
            acked: u64::from_ne_bytes(bytes),
            retrans: words[25],
            rtt_us: words[17],
            min_rtt_us: if len >= 152 { words[37] } else { 0 },
        })
    }
}

pub(crate) struct Queue {
    sampled: Instant,
    last: Option<Stats>,
    limit: usize,
    #[cfg(target_os = "android")]
    observed: Option<Stats>,
    #[cfg(target_os = "android")]
    observed_at: Instant,
}

impl Queue {
    pub fn new(fd: RawFd) -> Self {
        let last = Stats::read(fd);
        let limit = if last.is_some() { MAX / 2 } else { MAX };
        set_lowat(fd, limit);
        let now = Instant::now();
        Self {
            sampled: now,
            last,
            limit,
            #[cfg(target_os = "android")]
            observed: last,
            #[cfg(target_os = "android")]
            observed_at: now,
        }
    }

    pub fn limit(&self) -> usize {
        self.limit
    }

    // Only batch after the ACK rate has raised the budget above its
    // initial value. An unsupported TCP_INFO also has a large limit.
    pub fn can_batch(&self) -> bool {
        self.last.is_some() && self.limit > MAX / 2
    }

    // Keep diagnostic sampling separate from the controller. An extra
    // observation during a blocked write must not move its rate baseline,
    // change the next refresh time or count a TCP_INFO delta twice.
    #[cfg(target_os = "android")]
    fn observe(&mut self, now: Instant, next: Option<Stats>) {
        if let (Some(prev), Some(cur)) = (self.observed, next) {
            crate::upload::account_tcp(
                cur.acked.saturating_sub(prev.acked),
                cur.retrans.wrapping_sub(prev.retrans),
            );
        }
        self.observed_at = now;
        self.observed = next;
    }

    #[cfg(target_os = "android")]
    pub fn observe_blocked(&mut self, fd: RawFd, now: Instant) {
        if now.saturating_duration_since(self.observed_at) >= Duration::from_secs(1) {
            self.observe(now, Stats::read(fd));
        }
    }

    pub fn refresh(&mut self, fd: RawFd) {
        let now = Instant::now();
        let elapsed = now.duration_since(self.sampled);
        if elapsed < SAMPLE {
            return;
        }
        self.sampled = now;
        let sample = Stats::read(fd);
        #[cfg(target_os = "android")]
        self.observe(now, sample);
        let old = self.last;
        self.last = sample;
        let limit = match (old, sample) {
            (_, None) => MAX,
            (Some(prev), Some(cur)) => next_limit(self.limit, prev, cur, elapsed),
            _ => MAX / 2,
        };
        if self.limit != limit {
            self.limit = limit;
            set_lowat(fd, limit);
        }
    }
}

fn next_limit(current: usize, prev: Stats, cur: Stats, elapsed: Duration) -> usize {
    let base = match cur.min_rtt_us {
        0 | u32::MAX => cur.rtt_us,
        other => other,
    };
    let congested =
        cur.retrans != prev.retrans || cur.rtt_us.saturating_sub(base) > (base / 2).max(15_000);
    if congested {
        return MIN;
    }
    // Do not average across idle gaps, but keep evidence of loss or high RTT.
    if elapsed > Duration::from_secs(2) {
        return MAX / 2;
    }
    let bytes = cur.acked.saturating_sub(prev.acked);
    if bytes == 0 {
        return current;
    }
    // Budget a small fraction of one RTT in userspace, at most 25 ms.
    // Round up to page-sized steps and smooth recovery after loss.
    let budget_us = (base / 8).clamp(4_000, 25_000);
    let target = (u128::from(bytes) * u128::from(budget_us) / elapsed.as_micros())
        .clamp(MIN as u128, MAX as u128) as usize;
    // Round the midpoint towards the target. Always rounding up would
    // leave a slow connection stuck one step above the minimum.
    let target = target.next_multiple_of(4096);
    let half_step = current.abs_diff(target).div_ceil(2 * 4096) * 4096;
    if current < target {
        current + half_step
    } else {
        current - half_step
    }
}

fn set_lowat(fd: RawFd, limit: usize) {
    // Keep the OS's send/receive autotuning and BDP intact. Unsupported
    // kernels still get the application queue bound.
    let bytes = (limit / 2) as u32;
    unsafe {
        libc::setsockopt(
            fd,
            libc::IPPROTO_TCP,
            libc::TCP_NOTSENT_LOWAT,
            (&bytes as *const u32).cast(),
            std::mem::size_of_val(&bytes) as _,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn batching_requires_measured_capacity() {
        let mut queue = Queue {
            sampled: Instant::now(),
            last: None,
            limit: MAX,
            #[cfg(target_os = "android")]
            observed: None,
            #[cfg(target_os = "android")]
            observed_at: Instant::now(),
        };
        assert!(!queue.can_batch());
        queue.last = Some(Stats::default());
        assert!(queue.can_batch());
        for limit in [MAX / 2, MIN] {
            queue.limit = limit;
            assert!(!queue.can_batch());
        }
    }

    #[test]
    fn slow_and_fast_paths_reach_both_bounds() {
        let start = Stats { rtt_us: 100_000, ..Stats::default() };
        let slow = Stats { acked: 32_000, ..start };
        let fast = Stats { acked: 4_000_000, ..start };
        let mut limit = MAX;
        for _ in 0..5 {
            limit = next_limit(limit, start, slow, SAMPLE);
        }
        assert_eq!(limit, MIN);
        for _ in 0..5 {
            limit = next_limit(limit, start, fast, SAMPLE);
        }
        assert_eq!(limit, MAX);
        let gap = Duration::from_secs(3);
        assert_eq!(next_limit(MAX, start, fast, gap), MAX / 2);
        assert_eq!(next_limit(MAX, start, Stats { retrans: 1, ..slow }, gap), MIN);
    }

    #[test]
    fn loss_and_delay_shrink_only_the_unsent_queue() {
        let s = Stats {
            rtt_us: 150_000,
            min_rtt_us: 140_000,
            ..Stats::default()
        };
        let fast = Stats {
            acked: 4_000_000,
            ..s
        };
        let slow = Stats { acked: 32_000, ..s };
        assert!(next_limit(MAX / 2, s, fast, SAMPLE) > MAX / 2);
        assert!(next_limit(MAX / 2, s, slow, SAMPLE) < MAX / 2);
        assert_eq!(
            next_limit(MAX, s, Stats { retrans: 1, ..fast }, SAMPLE),
            MIN
        );
        assert_eq!(
            next_limit(
                MAX,
                s,
                Stats {
                    rtt_us: 300_000,
                    ..fast
                },
                SAMPLE
            ),
            MIN
        );
        assert_eq!(next_limit(MAX, s, s, SAMPLE), MAX);
        assert!(next_limit(MIN, s, fast, SAMPLE) > MIN);
    }
}
