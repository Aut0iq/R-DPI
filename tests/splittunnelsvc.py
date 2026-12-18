import socket
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('198.51.100.2', 9001))
s.listen(4)
print('tunnel service ready', flush=True)
while True:
    conn, peer = s.accept()
    print('tunnel conn from', peer, flush=True)
    conn.sendall(b'source=' + peer[0].encode())
    conn.close()
