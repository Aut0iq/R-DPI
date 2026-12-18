m = open('/mnt/f/Proto/src/main.rs').read()

old1 = '''    pad: &mut usize,
) -> Result<(), Box<dyn Error>> {'''
new1 = '''    pad: &mut usize,
    jitter: &mut u64,
) -> Result<(), Box<dyn Error>> {'''
assert old1 in m
m = m.replace(old1, new1)

old2 = '''                *pad = value;
            }'''
new2 = '''                *pad = value;
            }
            "--jitter" => {
                i += 1;
                let value: u64 = options
                    .get(i)
                    .ok_or("--jitter needs milliseconds")?
                    .parse()
                    .map_err(|_| "--jitter expects milliseconds")?;
                if value > 100 {
                    return Err("--jitter accepts at most 100 ms".into());
                }
                *jitter = value;
            }'''
assert old2 in m
m = m.replace(old2, new2, 1)

old3 = '''            let mut pad = rdpi::wire::PAD;
            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad)?;
            let listen = address(bind, true)?;'''
new3 = '''            let mut pad = rdpi::wire::PAD;
            let mut jitter = 0;
            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad, &mut jitter)?;
            let listen = address(bind, true)?;'''
assert old3 in m
m = m.replace(old3, new3)

old4 = '''            keys.front.pad = pad;
            keys.back.pad = pad;
            if tcp {'''
new4 = '''            keys.front.pad = pad;
            keys.back.pad = pad;
            keys.front.jitter = jitter;
            keys.back.jitter = jitter;
            if tcp {'''
assert old4 in m
m = m.replace(old4, new4)

old5 = '''            let mut pad = rdpi::wire::PAD;
            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad)?;
            let peer = address(addr, role == "x")?;'''
new5 = '''            let mut pad = rdpi::wire::PAD;
            let mut jitter = 0;
            parse_tcp_options(options, &mut tcp, &mut cfg, &mut pad, &mut jitter)?;
            let peer = address(addr, role == "x")?;'''
assert old5 in m
m = m.replace(old5, new5)

old6 = '''            keys.front.pad = pad;
            keys.back.pad = pad;
            let tun = tun::Tun::open(dev, client)?;'''
new6 = '''            keys.front.pad = pad;
            keys.back.pad = pad;
            keys.front.jitter = jitter;
            keys.back.jitter = jitter;
            let tun = tun::Tun::open(dev, client)?;'''
assert old6 in m
m = m.replace(old6, new6)

open('/mnt/f/Proto/src/main.rs', 'w', newline='\n').write(m)
print('main patched')
