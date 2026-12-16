#!/bin/sh
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH=/mnt/f/Proto/.build/cargo/bin:$PATH
cd /mnt/f/Proto
cargo test --release 2>&1 | grep -E 'running|test result|FAILED|panicked'
