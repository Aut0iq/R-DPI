#!/bin/sh
grep -oE 'text="[^"]{1,40}"' /mnt/f/Proto/tmp-ui.xml | sort -u | head -25
