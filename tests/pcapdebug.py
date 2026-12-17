data = open('/root/wire.pcap', 'rb').read()
print('size', len(data))
for sig, name in [(bytes([0x16, 0x03]), 'tls-handshake'), (bytes([0x17, 0x03]), 'tls-appdata')]:
    print(name, 'at', data.find(sig))
print('head hex:', data[:120].hex())
# pcap with no packets is exactly 24 bytes
