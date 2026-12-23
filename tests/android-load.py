"""HTTPS goodput and concurrent ping through the installed Android VPN."""
import argparse
import ipaddress
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile


class MeasurementError(RuntimeError):
    pass


def shell(cmd):
    return subprocess.check_output(["adb", "shell", cmd], text=True, timeout=70)


def check_route(mobile=False):
    if not re.search(r"\bdev tun\d+\b", shell("ip route get 1.1.1.1")):
        raise RuntimeError("ping target is outside the VPN")
    if mobile:
        if shell("settings get global wifi_on").strip() != "0":
            raise RuntimeError("turn Wi-Fi off for a mobile-only measurement")
        if not re.search(r"^default .*\bdev (?:rmnet|ccmni|pdp)", shell("ip -4 route show table all"), re.M):
            raise RuntimeError("no mobile IPv4 default route detected")
    elif not re.search(r"^wlan0\s+UP\b", shell("ip -br addr show wlan0")):
        raise RuntimeError("Wi-Fi is down")


def summarize(output, mode):
    start, stop = 0, math.inf
    rate = ""
    if mode != "idle":
        result = re.search(r"RESULT (\d+) (\d+) ([\d.]+)", output)
        if "unexpected VPN exit" in output:
            raise RuntimeError("unexpected VPN exit")
        if not result:
            raise MeasurementError("no completed HTTP transfer")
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
        raise MeasurementError("no timed ping replies")
    times = sorted(samples.values())
    gaps = max(samples) - min(samples) + 1 - len(times)
    stats = " ".join(f"p{p}={times[math.ceil(len(times)*p/100)-1]:g}" for p in (50, 95, 99))
    print(f"{mode}{rate} RTT ms {stats} n={len(times)} seq_gaps={gaps}", flush=True)


def measure(jar, exit_ip, mode, mobile=False):
    check_route(mobile)
    ping = "ping -D -i 0.2"
    if mode == "idle":
        output = shell(f"{ping} -c 25 -W 2 1.1.1.1")
    else:
        size = {"up": 1200000, "down": 2000000, "short": 350000}.get(mode) if mobile else None
        direction = "up" if mode == "short" else mode
        output = shell(
            f"{ping} -w 58 1.1.1.1 & pp=$!; "
            f"CLASSPATH={jar} timeout 50 app_process /system/bin RdpiLoad {exit_ip} {direction} {size or ''}; "
            f"sleep {4 if mobile else 2}; kill -INT $pp; wait $pp || true"
        )
    check_route(mobile)
    summarize(output, mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exit_ip", type=ipaddress.IPv4Address)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--mobile", action="store_true", help="require Wi-Fi off and a cellular route")
    parser.add_argument("--short", action="store_true", help="only test 350 kB uploads with --mobile")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("rounds must be positive")
    if args.short and not args.mobile:
        parser.error("--short requires --mobile")
    check_route(args.mobile)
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
            failed = 0
            modes = ("short",) if args.short else ("up", "down")
            if args.mobile:
                measure(target, args.exit_ip, "idle", True)
            for _ in range(args.rounds):
                for mode in modes if args.mobile else ("idle", "down", "up"):
                    try:
                        measure(target, args.exit_ip, mode, args.mobile)
                    except MeasurementError as err:
                        if not args.mobile:
                            raise
                        failed += 1
                        print(f"{mode} failed: {err}", flush=True)
            if args.mobile:
                measure(target, args.exit_ip, "idle", True)
            if failed:
                raise SystemExit(f"{failed} unsuccessful measurements")
        finally:
            shell(f"rm -f {target}; rmdir {remote}")


if __name__ == "__main__":
    main()
