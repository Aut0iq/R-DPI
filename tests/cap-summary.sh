#!/bin/sh
# Test-only: human-readable summary of a capture on the server.
echo "-- total packets:"
tcpdump -n -r /tmp/x.cap 2>/dev/null | wc -l
echo "-- top talkers:"
tcpdump -n -r /tmp/x.cap 2>/dev/null | awk '{print $3}' | sed 's/\.[0-9]*$//' | sort | uniq -c | sort -rn | head -5
echo "-- sample:"
tcpdump -n -r /tmp/x.cap 2>/dev/null | head -4 | cut -c1-110
