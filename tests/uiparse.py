import re
import sys

x = open(sys.argv[1] if len(sys.argv) > 1 else '/mnt/f/Proto/tests/phone-ui.xml', encoding='utf-8', errors='replace').read()
for m in re.finditer(r'text="([^"]*)"[^>]*?bounds="(\[[^\]]+\]\[[^\]]+\])"', x):
    text, bounds = m.group(1), m.group(2)
    if text.strip():
        print(repr(text), bounds)
