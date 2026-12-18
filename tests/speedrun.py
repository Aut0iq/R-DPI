"""Drive one speedtest measurement on the phone.

Usage: python speedrun.py go        — launch speedtest, tap GO, wait, scrape
       python speedrun.py scrape    — just scrape the current screen

Results are read from the a11y tree; falls back to a screenshot in
.build/speed-last.png for manual reading.
"""
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

GO = (537, 962)


def sh(args, timeout=20):
    return subprocess.run(["adb", "shell"] + args, capture_output=True, timeout=timeout).stdout.decode(errors="replace")


def tap(x, y):
    sh(["input", "tap", str(x), str(y)])


def dump():
    sh(["uiautomator", "dump", "/sdcard/ui.xml"])
    subprocess.run(["adb", "pull", "/sdcard/ui.xml", r"F:\Proto\.build\ui.xml"],
                   capture_output=True, timeout=20)
    try:
        return list(ET.parse(r"F:\Proto\.build\ui.xml").iter("node"))
    except Exception:
        return []


def texts(nodes):
    out = []
    for n in nodes:
        t = n.get("text") or ""
        if t.strip():
            out.append((t, n.get("bounds"), n.get("class", "")))
    return out


def scrape():
    rows = []
    for t, bounds, cls in texts(dump()):
        rows.append((t, cls.rsplit(".", 1)[-1]))
    interesting = []
    for t, cls in rows:
        # speedtest shows numbers with units; collect anything numeric-ish
        if any(ch.isdigit() for ch in t):
            interesting.append(t)
    return interesting


def wait_results(timeout=150):
    """Poll until the screen shows Mbps-looking values or time out."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        found = scrape()
        joined = " | ".join(found)
        if "Мбит/с" in joined or "Mbps" in joined:
            return found
        time.sleep(4)
    return scrape()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "scrape"
    if cmd == "scrape":
        for t in scrape():
            print(t)
    elif cmd == "go":
        tap(*GO)
        print("tapped GO, waiting for results")
        for t in wait_results():
            print(t)
