t = open('/mnt/f/Proto/tests/splitreload-tail.sh').read()
idx = t.index('ip netns exec c python3 /mnt/f/Proto/tests/splitquery.py')
t = t[:idx] + 'ip netns exec c python3 /mnt/f/Proto/tests/splitreload-verify.py\necho "RELOAD TEST DONE"\n'
open('/mnt/f/Proto/tests/splitreload-tail.sh', 'w', newline='\n').write(t)
print('reload script finalized')
