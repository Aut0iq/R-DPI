"""HTTPS goodput and concurrent ping through the installed Android VPN."""
import argparse
import ipaddress
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile


def shell(cmd):
    return subprocess.check_output(["adb", "shell", cmd], text=True, timeout=70)


def check_route():
    if not re.search(r"\bdev tun\d+\b", shell("ip route get 1.1.1.1")):
        raise RuntimeError("ping target is outside the VPN")
    if not re.search(r"^wlan0\s+UP\b", shell("ip -br addr show wlan0")):
        raise RuntimeError("Wi-Fi is down")


def summarize(output, mode):
    start, stop = 0, math.inf
    rate = ""
    if mode != "idle":
        result = re.search(r"RESULT (\d+) (\d+) ([\d.]+)", output)
        if not result:
            raise RuntimeError("transfer failed, check the exit address and connectivity")
        start, stop = map(int, result.group(1, 2))
        rate = f" {float(result[3]):.2f} Mbps"
    # Include slow replies that arrive after HTTP finishes. Exclude warm-up.
    samples = {}
    for timestamp, seq, ms in re.findall(
        r"\[([\d.]+)\].*?icmp_seq=(\d+).*?time=([\d.]+)", output
    ):
        sent = float(timestamp) * 1000 - float(ms)
        if start <= sent < stop:
            samples.setdefault(int(seq), float(ms))
    if not samples:
        raise RuntimeError("no timed ping replies")
    times = sorted(samples.values())
    gaps = max(samples) - min(samples) + 1 - len(times)
    stats = " ".join(f"p{p}={times[math.ceil(len(times)*p/100)-1]:g}" for p in (50, 95, 99))
    print(f"{mode}{rate} RTT ms {stats} n={len(times)} seq_gaps={gaps}", flush=True)


def measure(jar, exit_ip, mode):
    check_route()
    ping = "ping -D -i 0.2"
    if mode == "idle":
        output = shell(f"{ping} -c 25 -W 2 1.1.1.1")
    else:
        output = shell(
            f"{ping} -w 58 1.1.1.1 & pp=$!; "
            f"CLASSPATH={jar} timeout 50 app_process /system/bin RdpiLoad {exit_ip} {mode}; "
            "sleep 2; kill -INT $pp; wait $pp"
        )
    check_route()
    summarize(output, mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exit_ip", type=ipaddress.IPv4Address)
    parser.add_argument("--rounds", type=int, default=1)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("rounds must be positive")
    check_route()
    tools = Path(os.environ["ANDROID_HOME"]) / "build-tools"
    d8 = tools / "35.0.0" / ("d8.bat" if os.name == "nt" else "d8")
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(__file__).with_name("RdpiLoad.java")
        jar = Path(tmp) / "load.jar"
        subprocess.run(["javac", "--release", "8", "-d", tmp, source], check=True)
        subprocess.run([d8, "--min-api", "26", "--output", jar, Path(tmp) / "RdpiLoad.class"],
                       check=True)
        remote = shell("mktemp -d /data/local/tmp/rdpi.XXXXXX").strip()
        if not re.fullmatch(r"/data/local/tmp/rdpi\.[a-zA-Z0-9]{6}", remote):
            raise RuntimeError("unexpected temporary directory")
        target = remote + "/load.jar"
        try:
            subprocess.run(["adb", "push", jar, target], check=True)
            shell(f"chmod 444 {target}")
            for _ in range(args.rounds):
                for mode in ("idle", "down", "up"):
                    measure(target, args.exit_ip, mode)
        finally:
            shell(f"rm -f {target}; rmdir {remote}")


if __name__ == "__main__":
    main()
