script = """#!/bin/bash
export RUSTUP_HOME=/mnt/f/Proto/.build/rustup
export CARGO_HOME=/mnt/f/Proto/.build/cargo
export PATH="/mnt/f/Proto/.build/cargo/bin:$PATH"
cd /mnt/f/Proto || exit 1
echo "=== rebuild final binary (v6 header fix)"
cargo build --release --locked 2>&1 | grep -E 'error|Finished' | tail -1
echo "=== NEW binary + LINK_MTU=1400 + DROP_FRAG — must PASS (DF+clamp means no fragments)"
timeout 180 env LINK_MTU=1400 UDP_SIZE=1100 DROP_FRAG=1 sh tests/linux-netns.sh target/release/proto 2>&1 | tail -2
echo "NEW-EXIT=$?"
echo "=== OLD binary + LINK_MTU=1400 + DROP_FRAG — must FAIL (fragments die)"
timeout 120 env LINK_MTU=1400 UDP_SIZE=1100 DROP_FRAG=1 sh tests/linux-netns.sh /root/proto-old/target/release/proto 2>&1 | tail -3
echo "OLD-EXIT=$?"
echo "=== NEW binary plain LINK_MTU rerun after final edit"
timeout 180 env LINK_MTU=1400 UDP_SIZE=1100 sh tests/linux-netns.sh target/release/proto 2>&1 | tail -2
echo FRAGTEST-DONE
"""
with open('/mnt/f/Proto/tests/fragtest.sh', 'w', newline='\n') as f:
    f.write(script)
print('written')
