script = """#!/bin/bash
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH="/mnt/f/Proto/.build/cargo/bin:$PATH"
cd /mnt/f/Proto || exit 1
exec cargo "$@"
"""
with open('/mnt/f/Proto/tests/cargo.sh', 'w', newline='\n') as f:
    f.write(script)
print('written')
