#!/bin/sh
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH=/mnt/f/Proto/.build/cargo/bin:/usr/local/bin:/usr/bin:/bin
cd /mnt/f/Proto
cargo check 2>&1 | tail -n 1
cd android/native
cargo check 2>&1 | tail -n 1
echo "== lock versions =="
grep -A1 'name = "r-dpi"' /mnt/f/Proto/Cargo.lock | head -2
grep -A1 'name = "rdpi"' /mnt/f/Proto/android/native/Cargo.lock | head -2