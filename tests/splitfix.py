import subprocess

def sh(args, inp=None):
    return subprocess.run(["adb", "shell"] + args, input=inp, capture_output=True)

r = sh(["run-as", "app.rdpi", "cat", "/data/data/app.rdpi/shared_prefs/rdpi.xml"])
xml = r.stdout.decode("utf-8", errors="replace")
assert "<map>" in xml
entry = "    <string name=\"split\">direct geoip:ru</string>"
if "split" not in xml:
    xml = xml.replace("<map>\r\n", "<map>\r\n" + entry + "\r\n", 1)
    if "split" not in xml:
        xml = xml.replace("<map>\n", "<map>\n" + entry + "\n", 1)
assert "split" in xml, "insert failed"
with open(r"F:\Proto\.build\rdpi.xml", "w", encoding="utf-8", newline="") as f:
    f.write(xml)
subprocess.run(["adb", "push", r"F:\Proto\.build\rdpi.xml", "/sdcard/rdpi.xml"], capture_output=True)
r2 = sh(["run-as", "app.rdpi", "cp", "/sdcard/rdpi.xml", "/data/data/app.rdpi/shared_prefs/rdpi.xml"])
print("cp rc:", r2.returncode, r2.stderr.decode(errors="replace")[:80])
r3 = sh(["run-as", "app.rdpi", "cat", "/data/data/app.rdpi/shared_prefs/rdpi.xml"])
print("verify split:", "split" in r3.stdout.decode(errors="replace"))
