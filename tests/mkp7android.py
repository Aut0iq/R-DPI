a = open('/mnt/f/Proto/android/native/src/lib.rs').read()
old = '''Client::new(tun, keys, false).run_once(&UdpSocket::from(socket), Some(cancel), || {
            let _ = env.call_method(&receiver, "onReady", "()V", &[]);
        })'''
new = '''Client::new(tun, keys, false).run_once(&UdpSocket::from(socket), Some(cancel), || {
            let _ = env.call_method(&receiver, "onReady", "()V", &[]);
        }, None)'''
assert old in a, 'android call'
a = a.replace(old, new)
open('/mnt/f/Proto/android/native/src/lib.rs', 'w', newline='\n').write(a)
print('android patched')
