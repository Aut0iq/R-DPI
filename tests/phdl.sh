#!/system/bin/sh
# Download once through the tunnel from the relay host, report seconds and bytes.
start=$(date +%s)
out=$(timeout 45 nc 185.28.173.203 4488 2>/dev/null | wc -c)
end=$(date +%s)
sec=$(( end - start ))
echo "bytes=$out sec=$sec"
