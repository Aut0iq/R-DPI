path = '/mnt/f/Proto/.build/link.txt'
data = open(path).read().strip()
fixed = data.replace('/10.77.1.2/', '/10.77.0.2/')
assert fixed != data, 'no replacement made'
open(path, 'w').write(fixed + '\n')
print('link-fixed')
