#!/bin/bash
# Inspect author identity of recent commits and repair the last one if needed.
export GIT_DISCOVERY_ACROSS_FILESYSTEM=1
cd /mnt/f/Proto
echo ---RECENT---
git log -4 --format='%h | %an <%ae> | %s' | cat
echo ---SUBJECT-OF-HEAD---
git log -1 --format='%s' | cat
