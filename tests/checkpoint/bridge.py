#!/usr/bin/python3 -ISB
# SPDX-License-Identifier: GPL-2.0-only
"""Unprivileged one-use relay for the experimental Web fixture."""
import os
import re
import socket
import sys
import time

status = '/run/checkpoint-status'
endpoint = '/run/checkpoint-web/broker'


def state():
    try:
        with open(status) as stream:
            return [line.partition(' ')[2] for line in stream.read().splitlines()]
    except FileNotFoundError:
        return []


def verified(records):
    return (records.count('web') == 1 and 'restore 0' in records and
            records[-3:] == ['proof 1', 'http 401', 'done'])


def wait_verified(until):
    # Receiving a URL can precede the HTTP check. Keep it private until
    # verification finishes, using the original relay deadline.
    while time.monotonic() < until:
        records = state()
        if 'done' in records:
            return verified(records)
        time.sleep(.025)
    return False


def main():
    until = time.monotonic() + 160
    while not os.path.isdir(os.path.dirname(endpoint)):
        if time.monotonic() >= until:
            return 1
        time.sleep(.1)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(endpoint)
        server.listen(1)
        server.settimeout(.25)
        while time.monotonic() < until:
            try:
                peer, _ = server.accept()
            except socket.timeout:
                records = state()
                if 'done' in records and 'http 401' not in records:
                    return 1
                continue
            with peer:
                peer.settimeout(10)
                data = bytearray()
                while b'\n' not in data and len(data) < 512:
                    buf = peer.recv(512)
                    if not buf:
                        return 1
                    data.extend(buf)
                if not re.fullmatch(rb'http://127\.0\.0\.1:8080/\?token=[\w-]+\n', data):
                    return 1
                if not wait_verified(until):
                    return 1
                sys.stdout.buffer.write(data)
                sys.stdout.buffer.flush()
                peer.settimeout(None)
                peer.recv(1)
                return 1
    return 1


if __name__ == '__main__':
    os.umask(0o077)
    raise SystemExit(main())
