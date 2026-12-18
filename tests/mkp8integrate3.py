t = open('/mnt/f/Proto/src/node.rs').read()
# tun.name() doesn't exist — device name comes via Split::load param already
old = '''    let tun_name = tun.name().to_string();
    let client = Client::new(tun, keys, reliable);'''
new = '''    let client = Client::new(tun, keys, reliable);'''
assert old in t
t = t.replace(old, new)
old = '''    let mut split = split;
    let _ = tun_name;
    loop {'''
new = '''    let mut split = split;
    loop {'''
assert old in t
t = t.replace(old, new)
open('/mnt/f/Proto/src/node.rs', 'w', newline='\n').write(t)

# android: 6th param None
a = open('/mnt/f/Proto/android/native/src/lib.rs').read()
old = '        }, None)'
count = a.count(old)
assert count == 1, f'android call count {count}'
a = a.replace(old, '        }, None, None)')
open('/mnt/f/Proto/android/native/src/lib.rs', 'w', newline='\n').write(a)
print('node+android stage 3 ok')
