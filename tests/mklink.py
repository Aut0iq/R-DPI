import base64
c = open('/mnt/f/Proto/.build/c-wsl.key','rb').read()
assert len(c) == 81 and c[0:1] == b'c'
token = base64.urlsafe_b64encode(c).decode().rstrip('=')
assert len(token) == 108
link = f'rdpi://v3/tls/185.28.173.203/41001/10.77.0.2/invocation.ru/{token}'
open('/root/v3link.txt','w').write(link)
print('link len', len(link))
