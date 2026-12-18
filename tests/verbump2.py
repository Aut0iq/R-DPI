import re

p = '/mnt/f/Proto/Cargo.toml'
txt = open(p).read()
txt = txt.replace('version = "0.4.0"', 'version = "0.4.1"', 1)
open(p, 'w').write(txt)

for p in ['/mnt/f/Proto/Cargo.lock', '/mnt/f/Proto/android/native/Cargo.lock']:
    txt = open(p).read()
    txt2 = txt.replace('name = "r-dpi"\nversion = "0.4.0"', 'name = "r-dpi"\nversion = "0.4.1"')
    assert txt2 != txt, p
    open(p, 'w').write(txt2)

p = '/mnt/f/Proto/android/app/build.gradle.kts'
txt = open(p).read()
txt = txt.replace('versionCode = 10', 'versionCode = 11')
txt = txt.replace('versionName = "0.4.0"', 'versionName = "0.4.1"')
open(p, 'w').write(txt)
print('bumped to 0.4.1 / vc11')
