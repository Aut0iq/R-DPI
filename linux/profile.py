#!/usr/bin/env python3
"""Export a private R-DPI client file as a local connection link."""
import argparse
import base64
import ipaddress
import os
import stat
import sys


def link(path, entry, port, client, tcp=False, mask=None):
    if not 1 <= port <= 65535 or entry.packed[0] in (0, 127) or entry.packed[0] >= 224 or entry.is_link_local:
        raise ValueError("invalid server address or port")
    if not any(client in ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("client address must be private")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as src:
        meta = os.fstat(src.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_mode & 0o077:
            raise ValueError("use a private client file with mode 0600 or 0400")
        raw = src.read(82)
    if len(raw) != 81 or raw[0:1] != b"c" or raw[17:49] == raw[49:] or not all((any(raw[17:49]), any(raw[49:]))):
        raise ValueError("expected a valid c.key")
    token = base64.urlsafe_b64encode(raw).decode("ascii")
    if mask is not None:
        if len(mask) > 253 or not mask.replace("-", "").replace(".", "").isalnum() or "." not in mask:
            raise ValueError("invalid cover domain")
        return f"rdpi://v3/tls/{entry}/{port}/{client}/{mask}/{token}"
    mode = "tcp" if tcp else "udp"
    return f"rdpi://v2/{mode}/{entry}/{port}/{client}/{token}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key")
    parser.add_argument("entry", type=ipaddress.IPv4Address)
    parser.add_argument("--port", type=int, default=41001)
    parser.add_argument("--client", type=ipaddress.IPv4Address, default="10.77.0.2")
    parser.add_argument("--tcp", action="store_true")
    parser.add_argument("--mask", metavar="DOMAIN", default=None)
    args = parser.parse_args()
    try:
        sys.stdout.write(link(args.key, args.entry, args.port, args.client, args.tcp, args.mask))
    except (ValueError, OSError) as error:
        parser.error(str(error))
