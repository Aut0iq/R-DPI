"""Run one full speedtest cycle for a transport and capture the result.

Usage: python matrix.py udp|tcp|tls <tag>
Writes .build/speed-<tag>.png and prints scrape output.
"""
import subprocess
import sys
import time

SPEEDTEST = "org.zwanoo.android.speedtest"


def sh(args, timeout=20):
    return subprocess.run(["adb", "shell"] + args, capture_output=True, timeout=timeout).stdout.decode(errors="replace")


def tap(x, y):
    sh(["input", "tap", str(x), str(y)])


def shot(name):
    sh(["screencap", "-p", "/sdcard/scr.png"])
    subprocess.run(["adb", "pull", "/sdcard/scr.png", f"F:\\Proto\\.build\\speed-{name}.png"],
                   capture_output=True, timeout=20)


def run(mode, tag):
    # clean deterministic speedtest state
    sh(["am", "force-stop", SPEEDTEST])
    # connect the tunnel
    r = subprocess.run(["python", r"F:\Proto\tests\vpndrive.py", "connect", mode], capture_output=True, timeout=120)
    print("connect:", r.stdout.decode().strip())
    if "FAILED" in r.stdout.decode():
        print("aborting, no tunnel")
        return
    # fresh speedtest
    subprocess.run(["adb", "shell", "monkey", "-p", SPEEDTEST, "-c", "android.intent.category.LAUNCHER", "1"],
                   capture_output=True, timeout=15)
    time.sleep(8)  # provider search
    tap(537, 963)  # GO
    print("test started")
    # watch progression: capture at 40s and 70s, use the later one
    time.sleep(40)
    shot(tag + "-mid")
    time.sleep(30)
    shot(tag)
    print("captured", tag)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
