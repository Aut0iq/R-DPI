script = """#!/bin/bash
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH="/mnt/f/Proto/.build/cargo/bin:$PATH"
cd /mnt/f/Proto || exit 1
cargo test --release --locked 2>&1 | grep -E 'test result|error' | tail -3
cd android/native || exit 1
cargo check --locked 2>&1 | tail -2
echo LOCKCHECK-DONE
"""
with open('/mnt/f/Proto/tests/lockcheck.sh', 'w', newline='\n') as f:
    f.write(script)
print('written')
