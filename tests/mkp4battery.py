script = """#!/bin/bash
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH="/mnt/f/Proto/.build/cargo/bin:$PATH"
cd /mnt/f/Proto || exit 1
echo "=== build release"
cargo build --release --locked 2>&1 | grep -E 'error|Finished' | tail -1
echo "=== netns default (jitter 0 regression) — expect rtt ~0.3ms"
sh tests/linux-netns.sh target/release/proto 2>&1 | grep -E 'rtt|PASS|FAIL'
echo "=== netns --jitter 2 — expect rtt avg noticeably higher (~4ms)"
sh tests/linux-netns.sh target/release/proto --jitter 2 2>&1 | grep -E 'rtt|PASS|FAIL'
echo "=== netns --jitter 2 --reliable"
sh tests/linux-netns.sh target/release/proto --jitter 2 --reliable 2>&1 | grep -E 'rtt|PASS|FAIL'
echo "=== netns --jitter 5 combined with pad+linkmtu stress"
LINK_MTU=1400 UDP_SIZE=1100 sh tests/linux-netns.sh target/release/proto --jitter 5 --pad 64 2>&1 | grep -E 'rtt|PASS|FAIL'
echo "=== android native check"
cd android/native 2>/dev/null && cargo check --locked 2>&1 | tail -1
echo P4-TESTS-DONE
"""
with open('/mnt/f/Proto/tests/p4test.sh', 'w', newline='\n') as f:
    f.write(script)
print('written')
