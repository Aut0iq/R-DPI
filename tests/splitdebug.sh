#!/bin/bash
# interactive split debug: bring the stand up, inspect nft/routes/conntrack
exec unshare --user --map-root-user --net --mount --pid --fork --mount-proc \
    bash /mnt/f/Proto/tests/splitdebug-inner.sh
