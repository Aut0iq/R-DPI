n = open('/mnt/f/Proto/src/nftsplit.rs').read()
old = 'type nat hook output priority srcnat; policy accept;'
assert old in n
n = n.replace(old, 'type nat hook postrouting priority srcnat; policy accept;')
open('/mnt/f/Proto/src/nftsplit.rs', 'w', newline='\n').write(n)
print('postrouting ok')
