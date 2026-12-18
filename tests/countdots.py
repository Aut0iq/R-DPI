import re

x = open('/mnt/f/Proto/tests/phone-ui.xml', encoding='utf-8', errors='replace').read()
m = re.search(r'text="(•+)"', x)
if m:
    print('dots in field:', len(m.group(1)))
link = open('/mnt/f/Proto/.build/link.txt', encoding='utf-8').read().strip()
print('link length:', len(link))
