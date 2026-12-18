import sys
import zipfile

apk = sys.argv[1] if len(sys.argv) > 1 else '/mnt/f/Proto/tests/phone-base.apk'
z = zipfile.ZipFile(apk)
print('--- entries (first 8):')
for n in z.namelist()[:8]:
    print(' ', n)
print('--- native libs:')
for n in z.namelist():
    if 'librdpi' in n:
        print(' ', n, z.getinfo(n).file_size)
found = {}
for n in z.namelist():
    if n.startswith('classes') and n.endswith('.dex'):
        data = z.read(n)
        found[n] = (data.count(b'fd77'), data.count(b'addRoute'), len(data))
for n, (f, a, sz) in found.items():
    print(f'--- {n}: size={sz} fd77={f} addRoute={a}')
