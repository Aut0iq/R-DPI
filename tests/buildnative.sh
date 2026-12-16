#!/bin/sh
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH=/mnt/f/Proto/.build/cargo/bin:$PATH
export ANDROID_NDK_HOME="/mnt/c/Users/AUT0IQ/AppData/Local/Android/Sdk/ndk/27.1.12297006"
cd /mnt/f/Proto/android
sh build-native.sh 2>&1 | grep -vE '^\s+(Compiling|Checking)' | tail -8
echo "== rebuild linux binary =="
cd /mnt/f/Proto
cargo build --release 2>&1 | tail -2
cp target/release/proto dist/proto-linux-amd64 && echo binary-copied
ls -la android/app/src/main/jniLibs/*/librdpi_jni.so
