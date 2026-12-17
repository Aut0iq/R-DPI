import re, sys
xml = open(r'F:\Proto\.build\emu-ui.xml', encoding='utf-8').read()
for m in re.finditer(r'text="([^"]*)"', xml):
    t = m.group(1).strip()
    if t:
        print(t[:70])
print('---buttons---')
for m in re.finditer(r'<node[^>]*clickable="true"[^>]*>', xml):
    txt = re.search(r'text="([^"]*)"', m.group(0))
    bnd = re.search(r'bounds="([^"]*)"', m.group(0))
    print((txt.group(1)[:40] if txt else '?'), bnd.group(1) if bnd else '')
