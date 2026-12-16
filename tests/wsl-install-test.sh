#!/bin/sh
# Test-only: full install.sh verification through the SSH harness in WSL.
set -eu

# 1. sshd + deploy user
if ! command -v sshd >/dev/null 2>&1 && [ ! -x /usr/sbin/sshd ]; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get -q update && apt-get -qy install --no-install-recommends openssh-server
fi
id rdpi-deploy >/dev/null 2>&1 || useradd -m -s /bin/sh rdpi-deploy
sed 's/\r$//' /mnt/f/Proto/tests/sshd-setup.sh > /tmp/sshd-setup.sh
sh /tmp/sshd-setup.sh
mkdir -p /run/sshd
if ! pgrep -x sshd >/dev/null 2>&1; then
    /usr/sbin/sshd -o ListenAddress=127.0.0.1:41922 -o PasswordAuthentication=no
fi
sleep 0.5
pgrep -x sshd >/dev/null && echo sshd-up

# 2. staged keys
rm -rf /tmp/rdpi-test/stage
mkdir -p /tmp/rdpi-test
/mnt/f/Proto/dist/proto-linux-amd64 init /tmp/rdpi-test/stage
ls /tmp/rdpi-test/stage

# 3. check-mode first (must be a no-op), then apply
sed 's/\r$//' /mnt/f/Proto/tests/ssh-provision-test.py > /tmp/ssh-provision-test.py
echo "== check mode =="
python3 /tmp/ssh-provision-test.py both 127.0.0.1 check 127.0.0.1 22 || echo CHECK-FAILED
echo "== apply mode =="
python3 /tmp/ssh-provision-test.py both 127.0.0.1 apply 127.0.0.1 22 || echo APPLY-FAILED

# 4. verify services and interfaces
echo "== services =="
for s in rdpi-net rdpi-r rdpi-x rdpi-r-tcp rdpi-x-tcp; do
    printf '%s: %s\n' "$s" "$(systemctl is-active "$s.service" 2>/dev/null || echo missing)"
done
echo "== interfaces =="
ip -brief link show rdpi0 2>/dev/null || echo rdpi0-missing
ip -brief link show rdpi1 2>/dev/null || echo rdpi1-missing
echo "== listeners =="
ss -lnt | grep 4100 || echo no-tcp-listeners
ss -lnu | grep 4100 || echo no-udp-listeners
echo INSTALL-TEST-DONE
