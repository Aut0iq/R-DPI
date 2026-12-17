#!/bin/sh
# Flip production TCP services to masked mode. Keys untouched; UDP untouched.
set -eu
cd /mnt/f/Proto
cp target/x86_64-unknown-linux-musl/release/proto /root/proto-mask

scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru /root/proto-mask root@185.28.173.203:/opt/rdpi/proto.new
scp -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi /root/proto-mask root@2.26.142.242:/opt/rdpi/proto.new

ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-ru root@185.28.173.203 '
    chmod 755 /opt/rdpi/proto.new
    mv /opt/rdpi/proto.new /opt/rdpi/proto
    sed -i "s|^ExecStart=/opt/rdpi/proto r /opt/rdpi/r.key 0.0.0.0:41001 2.26.142.242:41002 --tcp$|& --tls invocation.ru --cover invocation.ru:443|" /etc/systemd/system/rdpi-r-tcp.service
    grep ExecStart /etc/systemd/system/rdpi-r-tcp.service
    systemctl daemon-reload
    systemctl restart rdpi-r-tcp
    sleep 1
    systemctl is-active rdpi-r rdpi-r-tcp'
ssh -o StrictHostKeyChecking=no -i ~/.ssh/vpn-fi root@2.26.142.242 '
    chmod 755 /opt/rdpi/proto.new
    mv /opt/rdpi/proto.new /opt/rdpi/proto
    sed -i "s|^ExecStart=/opt/rdpi/proto x /opt/rdpi/x.key 0.0.0.0:41002 rdpi1 10.77.1.2 --tcp$|& --tls invocation.ru --cover invocation.ru:443|" /etc/systemd/system/rdpi-x-tcp.service
    grep ExecStart /etc/systemd/system/rdpi-x-tcp.service
    systemctl daemon-reload
    systemctl restart rdpi-x-tcp
    sleep 1
    systemctl is-active rdpi-x rdpi-x-tcp'
echo prod-flipped
