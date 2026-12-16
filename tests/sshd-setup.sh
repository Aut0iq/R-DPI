#!/bin/sh
# Test-only: passwordless-sudo deploy user and key auth for the SSH provisioning test.
set -eu
echo 'rdpi-deploy ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/rdpi-deploy
chmod 440 /etc/sudoers.d/rdpi-deploy
mkdir -p /home/rdpi-deploy/.ssh
[ -f /root/rdpi-test-key ] || ssh-keygen -t ed25519 -f /root/rdpi-test-key -N '' -q
cp /root/rdpi-test-key.pub /home/rdpi-deploy/.ssh/authorized_keys
chown -R rdpi-deploy:rdpi-deploy /home/rdpi-deploy/.ssh
chmod 700 /home/rdpi-deploy/.ssh
chmod 600 /home/rdpi-deploy/.ssh/authorized_keys
echo sshd-setup-done
