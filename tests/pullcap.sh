#!/bin/sh
scp -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203:/tmp/tcp41001.pcap /tmp/ru41001.pcap 2>&1 | tail -1
scp -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242:/tmp/tcp41002.pcap /tmp/fi41002.pcap 2>&1 | tail -1
ls -la /tmp/*.pcap
which tcpdump capinfos 2>/dev/null
echo "== ru pcap quick stats =="
tcpdump -r /tmp/ru41001.pcap -nn 2>/dev/null | awk '{print $NF}' | sort | uniq -c | sort -rn | head -5
echo "== connection count (SYNs) =="
tcpdump -r /tmp/ru41001.pcap -nn 2>/dev/null | grep -c "Flags \[S\]"
echo "== retransmissions on ru side =="
tcpdump -r /tmp/ru41001.pcap -nn -A 2>/dev/null | grep -c "Flags" 
echo "== total packets =="
tcpdump -r /tmp/ru41001.pcap -nn 2>/dev/null | wc -l
