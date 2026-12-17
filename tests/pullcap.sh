#!/bin/sh
scp -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/vpn-ru root@185.28.173.203:/tmp/wire.cap /tmp/wire.cap </dev/null 2>&1 | tail -1
ls -la /tmp/wire.cap
python3 /mnt/f/Proto/tests/analyze-wire.py
