#!/bin/sh
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH=/mnt/f/Proto/.build/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
cd /mnt/f/Proto
echo "== root tests =="
cargo test --release --locked 2>&1 | grep -E 'running|test result|FAILED|panicked|^error' | tail -8
echo "== android native check =="
cd android/native
cargo check --locked 2>&1 | tail -3
