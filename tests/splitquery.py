import socket
import struct

def query(name, qid, qtype=1):
    out = bytearray(struct.pack('!HHHHHH', qid, 0x0100, 1, 0, 0, 0))
    for label in name.split('.'):
        out.append(len(label))
        out += label.encode()
    out += b'\x00' + struct.pack('!HH', qtype, 1)
    return bytes(out)

for name, qid in [('direct.example', 0x3000), ('tunnel.example', 0x3100)]:
    for attempt in range(30):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.4)
        sock.sendto(query(name, qid + attempt), ('127.0.0.1', 5353))
        try:
            data, _ = sock.recvfrom(8192)
            if data[7] == 1:
                print(name, '->', socket.inet_ntoa(data[-4:]), flush=True)
                break
        except TimeoutError:
            pass
        sock.close()
