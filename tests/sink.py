import socket
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('0.0.0.0', 41099))
s.listen(1)
print('ready', flush=True)
c, _ = s.accept()
data = b'x' * 65536
while True:
    try:
        c.sendall(data)
    except Exception:
        break
