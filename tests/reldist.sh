#!/bin/sh
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH=/mnt/f/Proto/.build/cargo/bin:$PATH
cd /mnt/f/Proto
cargo build --release 2>&1 | tail -2
cp target/release/proto dist/proto-linux-amd64
ls -la dist/proto-linux-amd64
echo RELDIST-DONE
