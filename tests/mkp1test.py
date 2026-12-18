script = """#!/bin/bash
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH="/mnt/f/Proto/.build/cargo/bin:$PATH"
cd /mnt/f/Proto || exit 1
echo "=== cargo test --release --locked"
cargo test --release --locked 2>&1 | grep -E 'test result|error|FAILED|panicked' | head -8
echo "=== build release"
cargo build --release --locked 2>&1 | tail -1
echo "=== netns default (base 32)"
sh tests/linux-netns.sh target/release/proto 2>&1 | tail -2
echo "=== netns --pad 0"
sh tests/linux-netns.sh target/release/proto --pad 0 2>&1 | tail -2
echo "=== netns --pad 64"
sh tests/linux-netns.sh target/release/proto --pad 64 2>&1 | tail -2
echo "=== netns tcp --pad 64"
sh tests/linux-netns.sh target/release/proto --tcp --pad 64 2>&1 | tail -2
echo "=== netns tcp --pad 0"
sh tests/linux-netns.sh target/release/proto --tcp --pad 0 2>&1 | tail -2
echo P1-TESTS-DONE
"""
with open('/mnt/f/Proto/tests/p1test.sh', 'w', newline='\n') as f:
    f.write(script)
print('written')
