"""Drive the rdpi app: connect/disconnect/select transport, with verification.

Usage: python vpndrive.py connect udp|tcp|tls
       python vpndrive.py disconnect
       python vpndrive.py state
"""
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

# transport selector segment centers, measured on the main screen layout
SEGMENTS = {"udp": (226, 1347), "tcp": (540, 1347), "tls": (854, 1347)}
CONNECT = (540, 1150)


def sh(args, timeout=20):
    return subprocess.run(["adb", "shell"] + args, capture_output=True, timeout=timeout).stdout.decode(errors="replace")


def tap(x, y):
    sh(["input", "tap", str(x), str(y)])


def tun_ip():
    out = sh(["ip", "addr", "show", "tun0"])
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("inet "):
            return line.split()[1].split("/")[0]
    return None


def wake_app():
    sh(["input", "keyevent", "KEYCODE_WAKEUP"])
    subprocess.run(["adb", "shell", "monkey", "-p", "app.rdpi",
                    "-c", "android.intent.category.LAUNCHER", "1"], capture_output=True, timeout=15)
    time.sleep(2.5)


def ui_lines():
    sh(["uiautomator", "dump", "/sdcard/ui.xml"])
    subprocess.run(["adb", "pull", "/sdcard/ui.xml", r"F:\Proto\.build\ui.xml"],
                   capture_output=True, timeout=20)
    try:
        return [(n.get("text") or "", n.get("bounds")) for n in ET.parse(r"F:\Proto\.build\ui.xml").iter("node")]
    except Exception:
        return []


def connect(mode):
    wake_app()
    tap(*SEGMENTS[mode])
    time.sleep(0.8)
    tap(*CONNECT)
    for _ in range(20):
        time.sleep(2)
        ip = tun_ip()
        if ip:
            return ip
    return None


def disconnect():
    wake_app()
    tap(*CONNECT)
    time.sleep(2)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "connect":
        ip = connect(sys.argv[2])
        print("tun:", ip if ip else "FAILED")
    elif cmd == "disconnect":
        disconnect()
        print("disconnected, tun:", tun_ip())
    elif cmd == "state":
        print("tun:", tun_ip())
