t = open('/mnt/f/Proto/src/node.rs').read()
t = t.replace('return Ok((false, false));', 'return Ok((false, false, false));')
open('/mnt/f/Proto/src/node.rs', 'w', newline='\n').write(t)
print('fixed tuple')
