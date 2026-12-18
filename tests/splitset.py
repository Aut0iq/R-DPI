"""Toggle the Android app's split rules by rewriting shared_prefs directly.

Usage: python splitset.py on|off|show

The app must be force-stopped BEFORE writing: SharedPreferences caches the
file in memory and any later apply() from a running process flushes the
stale cache back over external edits. adb on Windows also translates LF to
CRLF in the pipe, so edits are done bytes-aware. Write path: push the file
to /sdcard, then pipe it into place through run-as (direct cp is denied by
/sdcard perms).
"""
import subprocess
import sys

RULE = "direct geoip:ru"
PREFS = "/data/data/app.rdpi/shared_prefs/rdpi.xml"


def sh(args, inp=None):
    return subprocess.run(["adb", "shell"] + args, input=inp, capture_output=True)


def read_prefs():
    r = sh(["run-as", "app.rdpi", "cat", PREFS])
    return r.stdout.decode("utf-8", errors="replace")


def write_prefs(xml):
    with open(r"F:\Proto\.build\rdpi.xml", "w", encoding="utf-8", newline="") as f:
        f.write(xml)
    subprocess.run(["adb", "push", r"F:\Proto\.build\rdpi.xml", "/sdcard/rdpi.xml"],
                   capture_output=True)
    script = 'cat /sdcard/rdpi.xml | run-as app.rdpi sh -c "cat > ' + PREFS + '"\n'
    with open(r"F:\Proto\.build\wrcp.sh", "w", encoding="ascii", newline="") as f:
        f.write(script)
    subprocess.run(["adb", "push", r"F:\Proto\.build\wrcp.sh", "/data/local/tmp/wrcp.sh"],
                   capture_output=True)
    r = sh(["sh", "/data/local/tmp/wrcp.sh"])
    if r.returncode != 0:
        raise SystemExit("write failed: " + r.stderr.decode(errors="replace"))


def set_split(rule):
    xml = read_prefs()
    assert "<map>" in xml, "prefs unreadable"
    lines = [ln for ln in xml.splitlines() if 'name="split"' not in ln]
    xml = "\r\n".join(lines) + "\r\n"
    if rule:
        entry = "    <string name=\"split\">" + rule + "</string>"
        xml = xml.replace("<map>\r\n", "<map>\r\n" + entry + "\r\n", 1)
        if "split" not in xml:
            xml = xml.replace("<map>\n", "<map>\n" + entry + "\n", 1)
    assert "split" in xml or not rule, "insert failed"
    write_prefs(xml)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "show":
        cur = read_prefs()
        print("split:", "direct geoip:ru" if 'name="split"' in cur else "(none)")
    elif cmd == "on":
        set_split(RULE)
        print("split set:", RULE, "— verify:", "split" in read_prefs())
    elif cmd == "off":
        set_split(None)
        print("split cleared — verify:", "split" not in read_prefs())
