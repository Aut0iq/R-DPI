#!/bin/sh
# Static musl build of the linux binary so glibc version stops mattering.
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH=/mnt/f/Proto/.build/cargo/bin:$PATH
cd /mnt/f/Proto
echo ---TARGETS---
rustup target list --installed 2>&1 | head -8
echo ---ADD-MUSL---
rustup target add x86_64-unknown-linux-musl 2>&1 | tail -2
echo ---BUILD---
cargo build --release --locked --target x86_64-unknown-linux-musl 2>&1 | tail -4
ls -la target/x86_64-unknown-linux-musl/release/proto 2>/dev/null
