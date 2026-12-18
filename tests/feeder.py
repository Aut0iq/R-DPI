import socket
import sys

srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(('0.0.0.0', 4488))
srv.listen(2)
print('feeder-up', flush=True)
chunk = b'\0' * 1048576
for _ in range(3):
    conn, _ = srv.accept()
    try:
        conn.settimeout(60)
        for _ in range(30):
            conn.sendall(chunk)
    except OSError:
        pass
    finally:
        conn.close()
