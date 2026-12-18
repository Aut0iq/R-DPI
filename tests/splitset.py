"""Toggle the Android app's split rules by rewriting shared_prefs directly.

Usage: python splitset.py on|off|show
The app must be force-stopped for the change to be picked up; the caller
reconnects afterwards anyway. run-as works because the installed build is
debuggable.
"""
import subprocess
import sys
import re

RULE = "direct geoip:ru"


def sh(cmd, input_bytes=None):
    r = subprocess.run(["adb", "shell"] + cmd, input=input_bytes, capture_output=True)
    return r.stdout


def current_xml():
    return sh(["run-as", "app.rdpi", "cat", "shared_prefs/rdpi.xml"]).decode()


def write_xml(text):
    r = subprocess.run(
        ["adb", "shell", "run-as app.rdpi sh -c 'cat > /data/data/app.rdpi/shared_prefs/rdpi.xml'"],
        input=text.encode(), capture_output=True,
    )
    if r.returncode != 0:
        raise SystemExit("write failed: " + r.stderr.decode(errors="replace"))


def set_split(rule):
    xml = current_xml()
    if "<string name=\"split\">" in xml:
        xml = re.sub(r'    <string name="split">[^\n]*\n', "", xml)
    if rule:
        entry = '    <string name="split">' + rule + "</string>\n"
        xml = xml.replace("<map>\n", "<map>\n" + entry, 1)
    write_xml(xml)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "show":
        m = re.search(r'name="split">([^<]*)', current_xml())
        print("split:", m.group(1) if m else "(none)")
    elif cmd == "on":
        set_split(RULE)
        print("split set:", RULE)
    elif cmd == "off":
        set_split(None)
        print("split cleared")
