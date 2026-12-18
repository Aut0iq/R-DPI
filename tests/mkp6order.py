s = open('/mnt/f/Proto/tests/linux-netns.sh').read()

v6_block = '''v6echo = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
v6echo.bind(("2001:db8:1::2", 9000))
v6echo.settimeout(12)
data, addr = v6echo.recvfrom(2048)
assert addr[0] == "2001:db8:1::1", addr  # masqueraded to the exit link address
print("observed exit v6:", addr[0])
v6echo.sendto(data[::-1], addr)
v6echo.close()

listener6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
listener6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener6.bind(("2001:db8:1::2", 9002))
listener6.listen(1)
listener6.settimeout(12)

listener = socket.socket()
listener.bind(("198.51.100.2", 9001))
listener.listen(1)
listener.settimeout(12)
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:'''

v4_first = '''listener = socket.socket()
listener.bind(("198.51.100.2", 9001))
listener.listen(1)
listener.settimeout(12)
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:'''

assert v6_block in s
# reorder: create listeners first, serve v4 echo first, then v6 echo
new_order = '''listener = socket.socket()
listener.bind(("198.51.100.2", 9001))
listener.listen(1)
listener.settimeout(12)

v6echo = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
v6echo.bind(("2001:db8:1::2", 9000))

listener6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
listener6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener6.bind(("2001:db8:1::2", 9002))
listener6.listen(1)
listener6.settimeout(12)

with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:'''
s = s.replace(v6_block, new_order)

# after the v4 echo serve block, insert the v6 echo serve before conn6 accept
old = '''    print("observed exit:", addr[0])
    sock.sendto(data[::-1], addr)
conn6, peer6 = listener6.accept()'''
new = '''    print("observed exit:", addr[0])
    sock.sendto(data[::-1], addr)

v6echo.settimeout(12)
data, addr = v6echo.recvfrom(2048)
assert addr[0] == "2001:db8:1::1", addr  # masqueraded to the exit link address
print("observed exit v6:", addr[0])
v6echo.sendto(data[::-1], addr)
v6echo.close()

conn6, peer6 = listener6.accept()'''
assert old in s
s = s.replace(old, new)

open('/mnt/f/Proto/tests/linux-netns.sh', 'w', newline='\n').write(s)
print('receiver reordered')
