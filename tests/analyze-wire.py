import sys

data = open('/tmp/wire.cap', 'rb').read()
# naive scan of pcap for TLS vs raw signatures in payload
# TLS ClientHello: 16 03 01 (or 16 03 03); raw proto frame: 00 xx where xx small length
tls_hits = 0
raw_hits = 0
sni_hits = 0
i = 0
while i < len(data) - 8:
    if data[i] == 0x16 and data[i+1] == 0x03 and data[i+2] in (1, 3):
        tls_hits += 1
        i += 4
        continue
    i += 1
if b'invocation.ru' in data:
    sni_hits = data.count(b'invocation.ru')
print(f'tls-record-signatures: {tls_hits}')
print(f'invocation.ru SNI occurrences: {sni_hits}')
# raw frame check: look for 00 20/00 40-ish noisek frame prefixes at packet starts — heuristic only
print('verdict:', 'TLS-SHAPED' if tls_hits > 0 and sni_hits > 0 else 'RAW-or-mixed')
