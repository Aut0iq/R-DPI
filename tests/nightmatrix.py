"""Overnight speedtest matrix runner.

Every cycle (~30 min) until the deadline:
  - probes both networks (ping loss/rtt, mobile RSRP/SNR)
  - for each network that is up: direct baseline + udp/tcp/tls tunnel rows
  - every measurement: screenshot + a11y dump + csv row

Results land in .build/night/<timestamp>/ and night.csv.
The screenshots are read visually afterwards; a11y dumps may carry digits.

Usage: python nightmatrix.py [deadline_hhmm]   (default 0630)
"""
import csv
import os
import subprocess
import sys
import time

ROOT = r"F:\Proto\.build\night"
CSV = os.path.join(ROOT, "night.csv")
GO = (537, 962)
SEGMENTS = {"udp": (226, 1347), "tcp": (540, 1347), "tls": (854, 1347)}
CONNECT = (540, 1150)
EXPECTED_TUN = {"udp": "10.77.0.2", "tcp": "10.77.1.2", "tls": "10.77.1.2"}


def sh(args, timeout=25):
    try:
        r = subprocess.run(["adb", "shell"] + args, capture_output=True, timeout=timeout)
        return r.stdout.decode(errors="replace")
    except Exception:
        return ""


def tap(x, y):
    sh(["input", "tap", str(x), str(y)])


def log(row):
    new = not os.path.exists(CSV)
    with open(CSV, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["ts", "network", "mode", "probe_loss", "probe_rtt",
                        "rsrp", "snr", "tun_ip", "shot", "a11y_digits", "note"])
        w.writerow(row)


def probe(iface_ping_target="1.1.1.1"):
    out = sh(["ping", "-c", "5", "-W", "2", iface_ping_target], timeout=20)
    loss, rtt = "", ""
    for line in out.splitlines():
        if "packet loss" in line:
            loss = line.split(",")[2].strip().split()[0] if len(line.split(",")) > 2 else ""
            for part in line.split(","):
                if "loss" in part:
                    loss = part.strip().split()[0]
        if "min/avg" in line:
            try:
                rtt = line.split("=")[1].split("/")[1]
            except Exception:
                pass
    return loss, rtt


def mobile_signal():
    out = sh(["dumpsys", "telephony.registry"], timeout=20)
    rsrp, snr = "", ""
    for line in out.splitlines():
        if "mLte=CellSignalStrengthLte" in line or ("CellSignalStrengthLte" in line and "rsrp" in line):
            for tok in line.split():
                if tok.startswith("rsrp="):
                    rsrp = tok.split("=")[1]
                if tok.startswith("rssnr="):
                    snr = tok.split("=")[1]
            if rsrp:
                break
    return rsrp, snr


def tun_ip():
    out = sh(["ip", "addr", "show", "tun0"])
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("inet "):
            return line.split()[1].split("/")[0]
    return None


PIN = "91485670"


def screen_nodes():
    sh(["rm", "-f", "/sdcard/ui.xml"])
    sh(["uiautomator", "dump", "/sdcard/ui.xml"], timeout=30)
    local = r"F:\Proto\.build\wake.xml"
    if os.path.exists(local):
        os.remove(local)
    subprocess.run(["adb", "pull", "/sdcard/ui.xml", local], capture_output=True, timeout=20)
    try:
        import xml.etree.ElementTree as ET
        return list(ET.parse(local).iter("node"))
    except Exception:
        return []


def wake():
    sh(["input", "keyevent", "KEYCODE_WAKEUP"])
    time.sleep(0.8)
    nodes = screen_nodes()
    pkgs = {n.get("package") or "" for n in nodes}
    if not any("systemui" in p or "keyguard" in p for p in pkgs):
        return  # not locked, nothing to do
    # lockscreen: swipe up to reach the pin pad
    sh(["input", "swipe", "540", "1800", "540", "700", "400"])
    time.sleep(1.4)
    nodes = screen_nodes()
    joined = " ".join(((n.get("text") or "") + " " + (n.get("content-desc") or "") + " " +
                       (n.get("resource-id") or "")) for n in nodes).lower()
    if "pin" in joined or "пин" in joined or "password" in joined:
        sh(["input", "text", PIN])
        sh(["input", "keyevent", "KEYCODE_ENTER"])
        time.sleep(1.5)


def launch(pkg):
    subprocess.run(["adb", "shell", "monkey", "-p", pkg,
                    "-c", "android.intent.category.LAUNCHER", "1"],
                   capture_output=True, timeout=15)


def vpn_connect(mode):
    want = EXPECTED_TUN[mode]
    if tun_ip():
        vpn_disconnect()  # tcp and tls share the address; always re-establish cleanly
    wake()
    launch("app.rdpi")
    time.sleep(3)
    tap(*SEGMENTS[mode])
    time.sleep(0.8)
    tap(*CONNECT)
    for _ in range(15):
        time.sleep(2)
        ip = tun_ip()
        if ip:
            return ip
    return None


def vpn_disconnect():
    if not tun_ip():
        return  # already down; tapping CONNECT would connect it
    wake()
    launch("app.rdpi")
    time.sleep(2.5)
    tap(*CONNECT)
    for _ in range(8):
        time.sleep(1.5)
        if not tun_ip():
            return


def set_wifi(on):
    sh(["svc", "wifi", "enable" if on else "disable"])
    time.sleep(6 if on else 3)


def shot_and_dump(folder, name):
    png = os.path.join(folder, name + ".png")
    xml = os.path.join(folder, name + ".xml")
    sh(["screencap", "-p", "/sdcard/scr.png"])
    subprocess.run(["adb", "pull", "/sdcard/scr.png", png], capture_output=True, timeout=20)
    # uiaomator sometimes silently fails; remove the stale copy first so we never
    # pull a previous dump, and retry once when that happens
    for attempt in range(2):
        sh(["rm", "-f", "/sdcard/ui.xml"])
        sh(["uiautomator", "dump", "/sdcard/ui.xml"], timeout=30)
        if os.path.exists(xml):
            os.remove(xml)
        r = subprocess.run(["adb", "pull", "/sdcard/ui.xml", xml], capture_output=True, timeout=20)
        if os.path.exists(xml):
            break
    digits = ""
    try:
        import xml.etree.ElementTree as ET
        vals = []
        for n in ET.parse(xml).iter("node"):
            t = n.get("text") or ""
            if any(ch.isdigit() for ch in t) and len(t) < 40:
                vals.append(t.strip())
        digits = " | ".join(vals[:12])
    except Exception:
        pass
    return png, digits


def speedtest_row(network, mode, folder, loss, rtt, rsrp, snr):
    """One measurement. mode: 'direct' or udp/tcp/tls."""
    note = ""
    tun = ""
    if mode != "direct":
        tun = vpn_connect(mode)
        if not tun:
            log([time.strftime("%H:%M:%S"), network, mode, loss, rtt, rsrp, snr,
                 "", "", "", "vpn connect failed"])
            return
    else:
        vpn_disconnect()
    # fresh speedtest
    sh(["am", "force-stop", "org.zwanoo.android.speedtest"])
    time.sleep(1)
    wake()
    launch("org.zwanoo.android.speedtest")
    time.sleep(13)  # provider search
    tap(*GO)
    time.sleep(15)
    tap(*GO)  # insurance in case the first tap landed during provider search
    digits = ""
    png = ""
    # slow networks stretch phases; sample three times and keep them all
    for wait, tag in ((30, "a"), (30, "b"), (30, "c")):
        time.sleep(wait)
        png, digits = shot_and_dump(folder, f"{network}-{mode}-{tag}")
    log([time.strftime("%H:%M:%S"), network, mode, loss, rtt, rsrp, snr,
         tun, os.path.basename(png), digits, note])
    if mode != "direct":
        vpn_disconnect()


def healthy(loss, rtt):
    try:
        if loss and float(loss.replace("%", "")) > 20:
            return False
        if rtt and float(rtt) > 600:
            return False
        return bool(rtt)
    except Exception:
        return False


def main():
    deadline_s = sys.argv[1] if len(sys.argv) > 1 else "0630"
    os.makedirs(ROOT, exist_ok=True)
    # keep screen awake while charging, long timeout
    sh(["settings", "put", "global", "stay_on_while_plugged_in", "7"])
    sh(["settings", "put", "system", "screen_off_timeout", "600000"])
    while True:
        now = time.strftime("%H%M")
        if now >= deadline_s and now < "1200":
            break
        stamp = time.strftime("%m%d-%H%M")
        folder = os.path.join(ROOT, stamp)
        os.makedirs(folder, exist_ok=True)
        print(f"=== cycle {stamp}", flush=True)
        for network, wifi_on in (("mobile", False), ("wifi", True)):
            set_wifi(wifi_on)
            time.sleep(4)
            loss, rtt = probe()
            rsrp, snr = mobile_signal() if network == "mobile" else ("", "")
            print(f"{network}: loss={loss} rtt={rtt} rsrp={rsrp} snr={snr}", flush=True)
            if not healthy(loss, rtt):
                log([time.strftime("%H:%M:%S"), network, "probe", loss, rtt, rsrp, snr,
                     "", "", "", "network sick, skipped"])
                continue
            speedtest_row(network, "direct", folder, loss, rtt, rsrp, snr)
            for mode in ("udp", "tcp", "tls"):
                speedtest_row(network, mode, folder, loss, rtt, rsrp, snr)
        # end of cycle: leave phone disconnected, wifi on (home baseline)
        vpn_disconnect()
        set_wifi(True)
        print("cycle done, sleeping 12 min", flush=True)
        time.sleep(12 * 60)
    print("deadline reached", flush=True)


if __name__ == "__main__":
    main()
