use std::collections::VecDeque;
use std::io::{self, Read, Write};
use std::net::TcpStream;
use std::os::fd::{AsRawFd, RawFd};

use crate::wire::MAX_WIRE;

// Pending outbound bytes above this cap make the pipe drop new data frames.
// Handshake-sized control frames are queued regardless; the cap exists so a
// slow link turns excess into loss instead of unbounded queueing delay.
pub const CAP: usize = 256 * 1024;

pub struct Pipe {
    stream: TcpStream,
    input: VecDeque<u8>,
    output: VecDeque<u8>,
}

fn interrupted(error: &io::Error) -> bool {
    error.kind() == io::ErrorKind::Interrupted
}

impl Pipe {
    pub fn new(stream: TcpStream) -> io::Result<Self> {
        stream.set_nonblocking(true)?;
        stream.set_nodelay(true)?;
        // Keepalive, or silently dropped connections (middlebox state expiry)
        // stay zombie-invisible for the whole retransmit timeout.
        let fd = stream.as_raw_fd();
        for (opt, val) in [
            (libc::TCP_KEEPIDLE, 30i32),
            (libc::TCP_KEEPINTVL, 10),
            (libc::TCP_KEEPCNT, 3),
        ] {
            unsafe {
                libc::setsockopt(
                    fd,
                    libc::IPPROTO_TCP,
                    opt,
                    &val as *const i32 as _,
                    std::mem::size_of::<i32>() as _,
                )
            };
        }
        unsafe {
            libc::setsockopt(
                fd,
                libc::SOL_SOCKET,
                libc::SO_KEEPALIVE,
                &1i32 as *const i32 as _,
                std::mem::size_of::<i32>() as _,
            )
        };
        Ok(Self {
            stream,
            input: VecDeque::new(),
            output: VecDeque::new(),
        })
    }

    pub fn fd(&self) -> RawFd {
        self.stream.as_raw_fd()
    }

    pub fn writable(&self) -> bool {
        !self.output.is_empty()
    }

    // Returns false when the frame was dropped because the queue is full.
    pub fn queue(&mut self, frame: &[u8], force: bool) -> bool {
        let len = frame.len() as u16;
        if !force && self.output.len() + frame.len() + 2 > CAP {
            return false;
        }
        self.output.extend(len.to_be_bytes());
        self.output.extend(frame.iter().copied());
        true
    }

    pub fn flush(&mut self) -> io::Result<()> {
        while !self.output.is_empty() {
            let contiguous = self.output.as_slices().0;
            match self.stream.write(contiguous) {
                Ok(0) => return Err(io::Error::new(io::ErrorKind::WriteZero, "pipe closed")),
                Ok(n) => { drop(self.output.drain(..n)); }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => return Ok(()),
                Err(e) if interrupted(&e) => continue,
                Err(e) => return Err(e),
            };
        }
        Ok(())
    }

    // Reads everything the kernel has and appends complete frames to `out`.
    // A clean close or any socket error is fatal to the circuit.
    pub fn receive(&mut self, out: &mut Vec<Vec<u8>>) -> io::Result<()> {
        let mut buf = [0u8; 64 * 1024];
        loop {
            match self.stream.read(&mut buf) {
                Ok(0) => {
                    return Err(io::Error::new(io::ErrorKind::UnexpectedEof, "pipe closed"));
                }
                Ok(n) => self.input.extend(&buf[..n]),
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(e) if interrupted(&e) => continue,
                Err(e) => return Err(e),
            }
        }
        loop {
            if self.input.len() < 2 {
                break;
            }
            let len = u16::from_be_bytes([self.input[0], self.input[1]]) as usize;
            if len > MAX_WIRE + 64 {
                return Err(io::Error::other("oversized frame in stream"));
            }
            if self.input.len() < 2 + len {
                break;
            }
            drop(self.input.drain(..2));
            let frame: Vec<u8> = self.input.drain(..len).collect();
            out.push(frame);
        }
        Ok(())
    }
}
