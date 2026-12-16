#!/usr/bin/env python3
"""Generate deterministic test keys for install.sh check-mode validation."""
import os
import sys

outdir = sys.argv[1] if len(sys.argv) > 1 else "."
raw = bytes(range(112))
for role in ("c", "r", "x"):
    first, second = {"c": (16, 80), "r": (16, 48), "x": (48, 80)}[role]
    key = bytearray(81)
    key[0] = ord(role)
    key[1:17] = raw[:16]
    key[17:49] = raw[first:first + 32]
    key[49:81] = raw[second:second + 32]
    path = os.path.join(outdir, role + ".key")
    with open(path, "wb") as f:
        f.write(key)
    os.chmod(path, 0o600)
print("keys written")
