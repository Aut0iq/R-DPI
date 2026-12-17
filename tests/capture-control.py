# Test-only orchestration: start/stop packet captures on the live RU/FI servers.
import subprocess
import sys
import os

home = os.environ["USERPROFILE"]
FI = ["ssh", "-o", "BatchMode=yes", "-i", home + "\\.ssh\\vpn-fi", "-o", "IdentitiesOnly=yes", "root@2.26.142.242"]
RU = ["ssh", "-o", "BatchMode=yes", "vpn-ru"]

def run(base, remote):
    r = subprocess.run(base + ["sh", "-c", remote], capture_output=True, timeout=60)
    return (r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")).strip()

mode = sys.argv[1] if len(sys.argv) > 1 else "start"

if mode == "start":
    for base, port, name in ((RU, 41001, "RU"), (FI, 41002, "FI")):
        out = run(base, f"pkill -f 'tcpdump -i any' 2>/dev/null; rm -f /tmp/x.cap; "
                        f"nohup tcpdump -i any -n -w /tmp/x.cap udp port {port} >/dev/null 2>&1 & "
                        f"sleep 1; pgrep -f 'tcpdump -i any' | head -1")
        print(name, "capture pid:", out.splitlines()[-1] if out else "none")
elif mode == "stop":
    for base, name in ((RU, "RU"), (FI, "FI")):
        out = run(base, "pkill -f 'tcpdump -i any'; sleep 0.5; ls -la /tmp/x.cap | awk '{print $5}'")
        print(name, "cap bytes:", out.splitlines()[-1] if out else "none")
elif mode == "fetch":
    for base, name in ((RU, "ru"), (FI, "fi")):
        data = subprocess.run(base + ["cat", "/tmp/x.cap"], capture_output=True, timeout=60).stdout
        open(f"F:\\Proto\\.build\\{name}.cap", "wb").write(data)
        print(name, "fetched", len(data))
