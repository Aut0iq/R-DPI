src = open('/mnt/f/Proto/tests/linux-netns.sh').read()
old_exec = 'exec unshare --user --map-root-user --net --mount --pid --fork --mount-proc \\\n        sh "$script" --isolated "$binary" "${2-}"'
assert old_exec in src, "exec line not found"
src = src.replace(old_exec, 'shift 2>/dev/null || true\n    exec unshare --user --map-root-user --net --mount --pid --fork --mount-proc \\\n        sh "$script" --isolated "$binary" "$@"')

old_case = '''case "$3" in
    "") set -- ;;
    --reliable) set -- --reliable ;;
    *) exit 2 ;;
esac'''
assert old_case in src, "case block not found"
src = src.replace(old_case, 'shift 2 || true')

old_r = 'ip netns exec r "$bin" r /run/keys/r.key 10.1.0.1:41001 10.2.0.2:41002 &'
assert old_r in src, "r line not found"
src = src.replace(old_r, 'ip netns exec r "$bin" r /run/keys/r.key 10.1.0.1:41001 10.2.0.2:41002 "$@" &')

open('/mnt/f/Proto/tests/linux-netns.sh','w').write(src)
print('netns patched')
