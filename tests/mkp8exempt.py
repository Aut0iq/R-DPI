n = open('/mnt/f/Proto/src/nftsplit.rs').read()
old = '''    out.push_str("    meta mark set ct mark\\n");
    out.push_str("    ct mark != 0 return\\n");'''
new = '''    out.push_str("    meta mark != 0 return\\n");
    out.push_str("    meta mark set ct mark\\n");
    out.push_str("    ct mark != 0 return\\n");'''
assert old in n, 'pin order'
n = n.replace(old, new)
open('/mnt/f/Proto/src/nftsplit.rs', 'w', newline='\n').write(n)

# daemon transport socket marked DIRECT, so its traffic to R never re-enters
# the tunnel it carries (spec: owned-transport exception)
t = open('/mnt/f/Proto/src/node.rs').read()
old = '''    let mut split = split;
    loop {
        let sock = connect(remote)?;'''
new = '''    let mut split = split;
    loop {
        let sock = connect(remote)?;
        if split.is_some() {
            // SO_MARK exempts the daemon's own transport in the classify
            // chain; harmless when no policy table exists.
            let mark: libc::c_int = 0x72;
            unsafe {
                libc::setsockopt(
                    sock.as_raw_fd(),
                    libc::SOL_SOCKET,
                    libc::SO_MARK,
                    &mark as *const _ as *const libc::c_void,
                    std::mem::size_of_val(&mark) as _,
                );
            }
        }'''
assert old in t, 'somark'
t = t.replace(old, new)
open('/mnt/f/Proto/src/node.rs', 'w', newline='\n').write(t)
print('exemptions ok')
