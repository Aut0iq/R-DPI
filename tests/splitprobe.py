import socket
for alias, tag in [('100.127.0.0', 'direct'), ('100.127.0.1', 'tunnel')]:
    try:
        conn = socket.create_connection((alias, 9001), timeout=2)
        print(tag, 'probe:', conn.recv(64), flush=True)
        conn.close()
    except OSError as e:
        print(tag, 'probe FAILED:', e, flush=True)
