# Test-only replication of the Android Provisioner SSH stream against a local sshd.
# Verifies: exec channel streaming order, command quoting, install.sh check over SSH.
import subprocess
import sys

ROLE = sys.argv[1] if len(sys.argv) > 1 else "both"
PEER = sys.argv[2] if len(sys.argv) > 2 else "127.0.0.1"
APPLY = len(sys.argv) > 3 and sys.argv[3] == "apply"
HOST = sys.argv[4] if len(sys.argv) > 4 else "127.0.0.1"
PORT = sys.argv[5] if len(sys.argv) > 5 else "41922"
USER = sys.argv[6] if len(sys.argv) > 6 else "rdpi-deploy"

base = "/mnt/f/Proto"
stage = "/tmp/rdpi-test/stage"

parts = []
parts.append(("install.sh", open(f"{base}/linux/install.sh", "rb").read()))
if APPLY:
    parts.append(("proto", open(f"{base}/dist/proto-linux-amd64", "rb").read()))
    parts.append(("exit.nft", open(f"{base}/linux/exit.nft", "rb").read()))
if ROLE != "x":
    parts.append(("r.key", open(f"{stage}/r.key", "rb").read()))
if ROLE != "r":
    parts.append(("x.key", open(f"{stage}/x.key", "rb").read()))

lines = ["set -eu", "umask 077", "d=$(mktemp -d /run/rdpi.XXXXXXXX)", 'cd "$d"']
lines.append("trap 'rm -f " + " ".join(n for n, _ in parts) + "; rmdir \"$d\"' EXIT")
for name, contents in parts:
    lines.append(f"head -c {len(contents)} > {name}")
    lines.append(f'[ "$(wc -c < {name})" -eq {len(contents)} ] || exit 44')
lines.append(f"/bin/sh ./install.sh {'apply' if APPLY else 'check'} {ROLE} {PEER}")
body = "\n".join(lines) + "\n"

prefix = "sudo -n -- " if USER != "root" else ""
command = prefix + "/bin/sh -c '" + body.replace("'", "'\\''") + "'"

payload = b"".join(c for _, c in parts)
result = subprocess.run(
    [
        "ssh", "-p", PORT, "-i", "/root/rdpi-test-key",
        "-o", "StrictHostKeyChecking=no", "-o", "BatchMode=yes",
        f"{USER}@{HOST}", command,
    ],
    input=payload,
    capture_output=True,
    timeout=120,
)
print("exit:", result.returncode)
if result.stdout:
    print("stdout:", result.stdout.decode(errors="replace")[-500:])
if result.stderr:
    print("stderr:", result.stderr.decode(errors="replace")[-500:])
sys.exit(0 if result.returncode == 0 else 1)
