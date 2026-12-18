"""Build contact sheets: crop the result-box area from each row's final
screenshot and tile them per cycle, so visual reading is one image per cycle.

Usage: python contact.py
"""
import os
import re
import sys

from PIL import Image, ImageDraw

ROOT = r"F:\Proto\.build\night"
# result boxes live in the top area; crop wide enough for down/up/ping row
CROP = (0, 150, 1080, 560)
ORDER = ["direct", "udp", "tcp", "tls"]


def main():
    for cyc in sorted(os.listdir(ROOT)):
        folder = os.path.join(ROOT, cyc)
        if not os.path.isdir(folder):
            continue
        strips = []
        for net in ("mobile", "wifi"):
            for mode in ORDER:
                for tag in ("c", "b", "a", ""):
                    name = f"{net}-{mode}-{tag}.png" if tag else f"{net}-{mode}.png"
                    p = os.path.join(folder, name)
                    if os.path.exists(p):
                        try:
                            im = Image.open(p).crop(CROP)
                        except Exception:
                            break
                        strip = im.resize((im.width // 2, im.height // 2))
                        canvas = Image.new("RGB", (strip.width, strip.height + 26), (20, 20, 30))
                        canvas.paste(strip, (0, 26))
                        d = ImageDraw.Draw(canvas)
                        d.text((6, 5), f"{net} {mode} {tag or 'x'}", fill=(255, 220, 100))
                        strips.append(canvas)
                        break
        if not strips:
            continue
        w = max(s.width for s in strips)
        h = sum(s.height for s in strips)
        sheet = Image.new("RGB", (w, h), (0, 0, 0))
        y = 0
        for s in strips:
            sheet.paste(s, (0, y))
            y += s.height
        out = os.path.join(ROOT, f"sheet-{cyc}.png")
        sheet.save(out)
        print(out, len(strips), "rows")


if __name__ == "__main__":
    main()
