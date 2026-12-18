#!/bin/sh
# CPU baseline + proto usage on both servers
for h in "185.28.173.203 vpn-ru RU" "2.26.142.242 vpn-fi FI"; do
  set -- $h
  echo "== $3 =="
  ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i /root/.ssh/$2 root@$1 '
    echo -n "cores: "; nproc
    echo -n "loadavg: "; cat /proc/loadavg
    echo -n "cpu model: "; grep -m1 "model name" /proc/cpuinfo | cut -d: -f2
    echo "-- top procs:"
    ps aux --sort=-%cpu | head -5 | awk "{printf \"%s %s%%cpu %s\n\", \$2, \$3, \$11}"
    echo "-- steal/iowait (vmstat 1s x3):"
    vmstat 1 3 | tail -1 | awk "{print \"us=\"\$13\" sy=\"\$14\" id=\"\$15\" wa=\"\$16\" st=\"\$17}"
  ' </dev/null 2>&1
done
