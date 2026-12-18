import socket
import struct

def question_end(wire):
    at = 12
    while wire[at] != 0:
        at += 1 + wire[at]
    return at + 5

def answer(query, ip):
    end = question_end(query)
    out = bytearray(query[:end])
    out[2] = 0x81
    out[3] = 0x80
    out[7] = 1
    out += b'\xc0\x0c' + struct.pack('!HHIH', 1, 1, 300, 4) + bytes(ip)
    return bytes(out)

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(('198.51.100.2', 5300))
print('upstream ready', flush=True)
while True:
    data, addr = sock.recvfrom(4096)
    q = data[12:60]
    if b'direct' in q:
        sock.sendto(answer(data, [10, 1, 0, 1]), addr)
    elif b'tunnel' in q:
        sock.sendto(answer(data, [198, 51, 100, 2]), addr)
