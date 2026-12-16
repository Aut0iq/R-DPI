pkill -f proto-linux-amd64
sleep 1
pgrep -f proto-linux-amd64 >/dev/null && echo STILL || echo STOPPED