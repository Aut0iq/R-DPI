script = """#!/bin/bash
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH="/mnt/f/Proto/.build/cargo/bin:$PATH"
cd /mnt/f/Proto || exit 1
echo "=== cargo test --release --locked"
cargo test --release --locked 2>&1 | grep -E 'test result|error|FAILED|panicked' | head -8
echo "=== build release"
cargo build --release --locked 2>&1 | grep -E 'error|Finished' | tail -1
echo "=== netns default regression"
sh tests/linux-netns.sh target/release/proto 2>&1 | tail -2
echo "=== netns reliable regression"
sh tests/linux-netns.sh target/release/proto --reliable 2>&1 | tail -2
echo "=== netns LINK_MTU=1400 (LIMIT feedback)"
LINK_MTU=1400 sh tests/linux-netns.sh target/release/proto 2>&1 | tail -2
echo "=== netns LINK_MTU=1400 reliable"
LINK_MTU=1400 sh tests/linux-netns.sh target/release/proto --reliable 2>&1 | tail -2
echo "=== netns tcp regression"
sh tests/linux-netns.sh target/release/proto --tcp 2>&1 | tail -2
echo P2-TESTS-DONE
"""
with open('/mnt/f/Proto/tests/p2test.sh', 'w', newline='\n') as f:
    f.write(script)
print('written')
