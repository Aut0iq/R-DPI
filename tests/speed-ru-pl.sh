#!/bin/sh
RU="ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203"
PL="ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -i ~/.ssh/vpn-pl root@31.77.72.252"

echo "== ensure iperf3 server on PL =="
$PL 'which iperf3 >/dev/null || (apt-get install -y iperf3 >/dev/null 2>&1); pkill iperf3 2>/dev/null; nohup iperf3 -s -D >/dev/null 2>&1 </dev/null; sleep 1; echo server-ready' </dev/null

echo "== PL as server: RU -> PL (upload direction from RU) =="
$RU 'which iperf3 >/dev/null && iperf3 -c 31.77.72.252 -t 8 2>/dev/null | grep -E "sender|receiver" | tail -2' </dev/null

echo "== reverse: PL -> RU (download direction) =="
$RU 'iperf3 -c 31.77.72.252 -t 8 -R 2>/dev/null | grep -E "sender|receiver" | tail -2' </dev/null

echo "== UDP reference 30M target =="
$RU 'iperf3 -c 31.77.72.252 -u -b 30M -t 5 2>/dev/null | grep -E "receiver" | tail -1' </dev/null

echo "== ping RTT =="
$RU 'ping -c 5 -i 0.3 31.77.72.252 2>/dev/null | tail -1' </dev/null
$PL 'pkill iperf3 2>/dev/null; echo cleaned' </dev/null
