#!/bin/bash
unshare --user --map-root-user --net bash /mnt/f/Proto/tests/nftsyntax-inner.sh
echo "outer=$?"
