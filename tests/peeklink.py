import re

data = open('/mnt/f/Proto/.build/link.txt', encoding='utf-8', errors='replace').read().strip()
print('len', len(data))
# shape only: scheme and parameter names, secrets redacted
shape = re.sub(r'=[^&#\s]+', '=<redacted>', data)
print(shape[:200])
