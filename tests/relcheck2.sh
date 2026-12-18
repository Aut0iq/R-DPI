#!/bin/sh
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH=/mnt/f/Proto/.build/cargo/bin:/usr/local/bin:/usr/bin:/bin
cd /mnt/f/Proto/android/native
cargo check --locked 2>&1 | tail -n 3