t = open('/mnt/f/Proto/src/main.rs').read()
old = 'plain-text country prefixes "CC CIDR" for the policy'
assert old in t
t = t.replace(old, 'plain-text country prefixes (CC CIDR lines) for the policy')
open('/mnt/f/Proto/src/main.rs', 'w', newline='\n').write(t)
print('usage fixed')
