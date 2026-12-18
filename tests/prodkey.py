import base64
import os

link = open('/mnt/f/Proto/.build/link.txt', encoding='utf-8').read().strip()
key_material = link.rsplit('/', 1)[1]
# base64url without padding
pad = '=' * (-len(key_material) % 4)
raw = base64.urlsafe_b64decode(key_material + pad)
assert len(raw) == 81, len(raw)
assert raw[0:1] == b'c', raw[0:1]
out = '/root/c-prod.key'
open(out, 'wb').write(raw)
os.chmod(out, 0o600)
print('key-ok', len(raw))
