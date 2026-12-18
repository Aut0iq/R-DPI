p = '/mnt/f/Proto/android/app/src/main/java/app/rdpi/TunnelService.kt'
src = open(p).read()
old = 'Regex("\\s+")'   # kotlin-invalid single backslash
new = 'Regex("' + '\\' * 2 + 's+")'  # kotlin-valid escaped backslash
assert old in src, 'pattern not found'
src = src.replace(old, new)
open(p, 'w').write(src)
print([l.strip() for l in src.splitlines() if 'Regex' in l][0])
