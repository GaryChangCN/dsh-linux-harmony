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


def relay(until):
    while not os.path.isdir(os.path.dirname(endpoint)):
        if time.monotonic() >= until or 'done' in state():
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
                if 'done' in records and not verified(records):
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


def cold_start(command, probe, output, *, pass_fds=()):
    # Run the stock unprivileged Web command against the same persistent
    # home. No checkpoint preload and no copies of credentials or profiles.
    import subprocess
    env = dict(os.environ, DSH_TELEMETRY_DISABLED='1', DSH_HOME=os.path.join(os.environ['HOME'], '.dsh'))
    with subprocess.Popen(command, env=env, pass_fds=pass_fds, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as child:
        try:
            while line := child.stdout.readline(2048):
                match = re.fullmatch(rb'dsh web: (http://127[.]0[.]0[.]1:8080/[?]token=[a-zA-Z0-9_-]{43})\r?\n', line)
                if not match:
                    continue
                until = time.monotonic() + 60
                while child.poll() is None and time.monotonic() < until:
                    try:
                        code = probe(3)
                    except OSError:
                        code = None
                    if code == 401:
                        output.write(match[1] + b'\n')
                        output.flush()
                        # Drain subsequent logs privately. Never pass through
                        # any CLI output or a second address to the broker.
                        while child.stdout.read(8192):
                            pass
                        return child.wait()
                    if code not in (404, None):
                        return 1
                    time.sleep(.05)
                return 1
            return 1
        finally:
            if child.poll() is None:
                child.terminate()


def can_start_cold(records):
    if records[-2:] == ['cold', 'done']:
        return True
    # A manual service restart has no second checkpoint attempt in this
    # kernel. Wait for the former server to release its profile and port.
    if not verified(records):
        return False
    from boot import wait_stopped
    try:
        with open('/run/checkpoint-pid') as stream:
            return wait_stopped(int(stream.read()))
    except (OSError, ValueError):
        return False


def exclusive_start(patch, probe, output):
    # Keep the lock in the CLI as well. On restart the relay can exit on
    # SIGTERM while its cold child is still flushing the persistent home.
    import fcntl
    with open(patch, 'rb') as guard:
        deadline = time.monotonic() + 15
        while True:
            try:
                fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    return 1
                time.sleep(.05)
        return cold_start(['/usr/local/bin/dsh', 'web', '--patch', patch,
                           '--no-open', '--host', '10.0.2.15', '--port', '8080',
                           '--public-url', 'http://127.0.0.1:8080', '--trusted-host', '127.0.0.1:8080'],
                          probe, output, pass_fds=(guard.fileno(),))


def main():
    directory = os.path.dirname(os.path.abspath(__file__))
    if not os.path.isfile(directory + '/beta'):
        return relay(time.monotonic() + 160)
    if os.path.lexists(directory + '/profile-check.cjs'):
        return 1
    until = time.monotonic() + 250
    if 'done' not in state():
        try:
            relay(until)
        except OSError:
            pass
        # A child that already handed a URL to the broker must not replace
        # it silently. Only a failed attempt can request a new launch.
        while 'done' not in state() and time.monotonic() < until:
            time.sleep(.05)
        if verified(state()):
            return 1
    sys.path.insert(0, directory)
    if not can_start_cold(state()):
        return 1
    from boot import probe
    return exclusive_start('/run/checkpoint-workspace.yml', probe, sys.stdout.buffer)


if __name__ == '__main__':
    os.umask(0o077)
    raise SystemExit(main())
