import sys

src, dst = sys.argv[1], sys.argv[2]
data = open(src, 'rb').read().replace(b'\r\n', b'\n').replace(b'\r', b'\n')
open(dst, 'wb').write(data)
print(dst, len(data))
