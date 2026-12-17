import base64

r = bytes.fromhex(open('/root/rkey.hex').read().strip())
x = bytes.fromhex(open('/root/xkey.hex').read().strip())
assert len(r) == 81 and len(x) == 81
assert r[0:1] == b'r' and x[0:1] == b'x'

# layout: role(1) id(16) first(32) second(32); r=(A,B), x=(B,E), c=(A,E)
id_r, id_x = r[1:17], x[1:17]
assert id_r == id_x, 'deployment ids differ'
A = r[17:49]
B_r, B_x = r[49:81], x[17:49]
assert B_r == B_x, 'shared secret B mismatch'
E = x[49:81]

c = b'c' + id_r + A + E
assert len(c) == 81
token = base64.urlsafe_b64encode(c).decode().rstrip('=')
assert len(token) == 108
link = f'rdpi://v3/tls/185.28.173.203/41001/10.77.0.2/invocation.ru/{token}'
open('/root/v3link.txt', 'w').write(link)
print('v3 link built, len', len(link))
print('c.key first byte ok, B cross-check passed')
