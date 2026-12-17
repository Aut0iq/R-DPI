import re
src = open(r'F:\Proto\tests\uix.xml', encoding='utf-8', errors='replace').read()
m = re.search('text="(•+)"', src)
print('bullets:', len(m.group(1)) if m else 'none')
print('expected: 167')
