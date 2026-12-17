#!/bin/sh
# Show TCP/UDP segment state and bounds, plus connection status
tr '<' '\n' < /mnt/f/Proto/tmp-ui.xml | grep -E 'text="(TCP|UDP)"' | sed 's/.*text="\([A-Z]*\)".*selected="\([a-z]*\)".*bounds="\([^"]*\)".*/\1 selected=\2 \3/'
echo "---"
if grep -q 'text="Подключено"' /mnt/f/Proto/tmp-ui.xml; then echo "state: CONNECTED"; else echo "state: not-connected"; fi
tr '<' '\n' < /mnt/f/Proto/tmp-ui.xml | grep -E 'text="(Подключиться|Отключиться)"' | grep -oE 'bounds="[^"]*"' | head -1
