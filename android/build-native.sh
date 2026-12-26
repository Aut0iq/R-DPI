#!/bin/sh
set -eu
cd "$(dirname "$0")"
ndk=${ANDROID_NDK_HOME:?Set ANDROID_NDK_HOME to an Android NDK r27 or newer}
for prebuilt in "$ndk"/toolchains/llvm/prebuilt/*; do
    [ -d "$prebuilt/sysroot" ] && break
done
for pair in aarch64:arm64-v8a x86_64:x86_64; do
    arch=${pair%:*}
    abi=${pair#*:}
    target=$arch-linux-android
    clang=$prebuilt/bin/${target}26-clang
    if [ -x "$clang" ] && [ -x "$prebuilt/bin/clang" ]; then
        export RUSTFLAGS="-C linker=$clang -C link-arg=-Wl,-z,max-page-size=16384"
    else
        # WSL can use the Windows NDK's target libraries with the host Rust linker.
        for rt in "$prebuilt"/lib/clang/*/lib/linux; do
            [ -f "$rt/$arch/libunwind.a" ] && break
        done
        sys=$prebuilt/sysroot/usr/lib/$target
        [ -f "$sys/26/libc.so" ] && [ -f "$rt/$arch/libunwind.a" ] || exit 1
        export RUSTFLAGS="-C linker=rust-lld -C linker-flavor=ld.lld -C link-arg=-z -C link-arg=max-page-size=16384 \
            -L native=$sys/26 -L native=$sys -L native=$rt/$arch \
            -C link-arg=$sys/26/crtbegin_so.o -C link-arg=-lunwind \
            -C link-arg=-ldl -C link-arg=-llog -C link-arg=-lm -C link-arg=-lc \
            -C link-arg=$rt/libclang_rt.builtins-$arch-android.a -C link-arg=$sys/26/crtend_so.o \
            -C link-arg=--no-undefined -C link-arg=-soname=librdpi_jni.so"
    fi
    cargo build --manifest-path native/Cargo.toml --locked --release --target "$target"
    install -Dm755 "native/target/$target/release/librdpi_jni.so" "app/src/main/jniLibs/$abi/librdpi_jni.so"
done
