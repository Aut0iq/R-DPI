import socket
import struct
import subprocess
import time

def query(name, qid, qtype=1):
    out = bytearray(struct.pack('!HHHHHH', qid, 0x0100, 1, 0, 0, 0))
    for label in name.split('.'):
        out.append(len(label))
        out += label.encode()
    out += b'\x00' + struct.pack('!HH', qtype, 1)
    return bytes(out)

alias = None
for attempt in range(40):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(0.4)
    sock.sendto(query('tunnel.example', 0x3000 + attempt), ('127.0.0.1', 5353))
    try:
        data, _ = sock.recvfrom(8192)
        if data[7] == 1:
            alias = socket.inet_ntoa(data[-4:])
            break
    except TimeoutError:
        pass
    sock.close()
assert alias, 'no alias for tunnel.example'
print('alias:', alias, flush=True)

def act_of(alias):
    out = subprocess.run(['nft', 'list', 'map', 'ip', 'rdpi_c', 'alias_act'],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        if alias in line:
            return line.strip()
    return None

before = act_of(alias)
print('before flip:', before, flush=True)
assert before and '0x00000071' in before, ('expected tunnel mark', before)

# flip the policy: tunnel.example now goes direct
with open('/run/policy.txt', 'w') as f:
    f.write('default deny\ndirect tunnel.example\n')

# the daemon polls mtime every tick; give it room
final = None
for _ in range(30):
    time.sleep(0.3)
    final = act_of(alias)
    if final and '0x00000072' in final:
        break
print('after flip:', final, flush=True)
assert final and '0x00000072' in final, ('expected direct mark after reload', final)
print('RELOAD VERIFIED: live binding re-decided without restart', flush=True)
