#!/usr/bin/env python3
"""Minimal DNS UDP query: send a wire-format query to 127.0.0.53:53 and decode the answer."""
import socket
import struct
import sys


def encode_name(name):
    out = b''
    for part in name.rstrip('.').split('.'):
        out += bytes([len(part)]) + part.encode()
    return out + b'\x00'


def query(name, qtype=1, server=('127.0.0.53', 53), timeout=5):
    tid = 0x1234
    flags = 0x0100  # RD
    hdr = struct.pack('>HHHHHH', tid, flags, 1, 0, 0, 0)
    q = encode_name(name) + struct.pack('>HH', qtype, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(hdr + q, server)
        data, _ = s.recvfrom(4096)
    except socket.timeout:
        return 'TIMEOUT'
    finally:
        s.close()
    rtid, rflags, qd, an, _, _ = struct.unpack('>HHHHHH', data[:12])
    rcode = rflags & 0xF
    tc = bool(rflags & 0x200)
    answers = []
    # skip question
    pos = 12
    while data[pos] != 0:
        pos += 1 + data[pos]
    pos += 5  # null + type + class
    for _ in range(an):
        # skip name (possibly compressed)
        while True:
            ln = data[pos]
            if ln == 0:
                pos += 1
                break
            if ln >= 0xC0:
                pos += 2
                break
            pos += 1 + ln
        rtype, rclass, ttl, rdlen = struct.unpack('>HHIH', data[pos:pos + 10])
        pos += 10
        rdata = data[pos:pos + rdlen]
        pos += rdlen
        if rtype == 1 and rdlen == 4:
            answers.append(socket.inet_ntoa(rdata))
        elif rtype == 5:
            answers.append('CNAME')
    return f'rcode={rcode} tc={int(tc)} an={an} answers={answers[:4]}'


if __name__ == '__main__':
    name = sys.argv[1] if len(sys.argv) > 1 else 'example.com'
    print(query(name))
