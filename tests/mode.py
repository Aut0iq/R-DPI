path = r'F:\Proto\tests\netns-speed.sh'
src = open(path, encoding='utf-8').read()
src = src.replace('''ip netns exec x "" x /run/keys/x.key 10.2.0.2:41002 proto0 10.77.0.2 &
ip netns exec r "" r /run/keys/r.key 10.1.0.1:41001 10.2.0.2:41002 &
ip netns exec c "" c /run/keys/c.key 10.1.0.1:41001 proto0 10.77.0.2 &''',
'''mode=
ip netns exec x "" x /run/keys/x.key 10.2.0.2:41002 proto0 10.77.0.2  &
ip netns exec r "" r /run/keys/r.key 10.1.0.1:41001 10.2.0.2:41002  &
ip netns exec c "" c /run/keys/c.key 10.1.0.1:41001 proto0 10.77.0.2  &''')
open(path, 'w', encoding='utf-8', newline='\n').write(src)
print('mode added')
