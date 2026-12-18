#!/bin/bash
exec unshare --user --map-root-user --net --mount --pid --fork --mount-proc bash /mnt/f/Proto/tests/splitreload-tail.sh
