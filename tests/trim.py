import re
path = r'F:\Proto\src\stream.rs'
src = open(path, encoding='utf-8').read()
idx = src.find('// Polls the given fds')
if idx > 0:
    src = src[:idx].rstrip() + '\n'
open(path, 'w', encoding='utf-8', newline='\n').write(src)
print('trimmed')
