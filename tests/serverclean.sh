#!/bin/bash
# cleanup leftover test litter on both servers; safe re-run
for host in "vpn-ru root@185.28.173.203" "vpn-fi root@2.26.142.242"; do
  set -- $host
  key=$1; addr=$2
  echo "== $addr"
  ssh -i ~/.ssh/$key -o BatchMode=yes -o ConnectTimeout=10 $addr '
    pkill -f "feeder[.]py" 2>/dev/null
    rm -f /tmp/feeder.py /tmp/proto.new /tmp/proto.musl /tmp/captest.pcap /tmp/cap2.pcap
    echo cleaned
    systemctl is-active rdpi-x rdpi-x-tcp rdpi-r rdpi-r-tcp 2>/dev/null | sort | uniq -c
  ' 2>&1 | grep -v '^Warning'
done
