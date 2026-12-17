path = r'F:\Proto\src\tcpnode.rs'
src = open(path, encoding='utf-8').read()
start = src.find('            for frame in frames {\n                let mut advance = false;')
endmark = '        // 4. Client connection: flushes and relay data upstream.'
end = src.find(endmark)
assert start > 0 and end > start, (start, end)

block = '''            for frame in frames {
                let taken = std::mem::replace(&mut stage, Stage::Idle);
                stage = match taken {
                    Stage::WaitExit {
                        mut conn,
                        front_ex,
                        mut back_ex,
                        since,
                    } => {
                        match keys.back.finish(&mut back_ex, &frame) {
                            Some((back, e2)) => match keys.front.answer(*front_ex, &e2) {
                                Some((front, a2)) => {
                                    conn.queue(&a2, true);
                                    let _ = conn.flush();
                                    eprintln!("session established (tcp)");
                                    Stage::Active(Link {
                                        conn,
                                        front,
                                        back,
                                        created: Instant::now(),
                                        last_in: Instant::now(),
                                    })
                                }
                                None => Stage::Idle,
                            },
                            None => Stage::WaitExit {
                                conn,
                                front_ex,
                                back_ex,
                                since,
                            },
                        }
                    }
                    Stage::Active(mut link) => {
                        if let Some(inner) = link.back.open(&frame) {
                            seal(&mut link.conn, &mut link.front, &inner.body, false);
                            link.last_in = Instant::now();
                        }
                        Stage::Active(link)
                    }
                    Stage::Idle => Stage::Idle,
                };
            }
        }

'''
src = src[:start] + block + src[end:]
open(path, 'w', encoding='utf-8', newline='\n').write(src)
print('fixed')
