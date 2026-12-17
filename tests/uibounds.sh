#!/bin/sh
grep -oE 'text="(Отключиться|Подключиться)"[^>]*bounds="[^"]*"' /mnt/f/Proto/tmp-ui.xml | head -2
grep -oE 'bounds="\[[0-9,]*\]\[[0-9,]*\]"[^>]*text="(Отключиться|Подключиться)"' /mnt/f/Proto/tmp-ui.xml | head -2
# fallback: print any line fragment with bounds near connect text
tr '>' '\n' < /mnt/f/Proto/tmp-ui.xml | grep -E 'Отключиться|Подключиться' | grep -oE 'bounds="[^"]*"' | head -2
