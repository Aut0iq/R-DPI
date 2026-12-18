import socket
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('10.1.0.1', 9001))
s.listen(4)
print('direct service ready', flush=True)
while True:
    conn, peer = s.accept()
    print('direct conn from', peer, flush=True)
    conn.sendall(b'source=' + peer[0].encode())
    conn.close()
