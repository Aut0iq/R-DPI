#!/bin/sh
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH=/mnt/f/Proto/.build/cargo/bin:$PATH
cd /mnt/f/Proto/android/native
cargo update --workspace 2>&1 | tail -3
grep -A1 'name = "r-dpi"' Cargo.lock | head -2
