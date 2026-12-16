#!/bin/sh
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH=/mnt/f/Proto/.build/cargo/bin:$PATH
cd /mnt/f/Proto
echo "== cargo check core =="
cargo check --release 2>&1 | tail -4
echo "== cargo check jni =="
cargo check --manifest-path android/native/Cargo.toml --release 2>&1 | tail -6
