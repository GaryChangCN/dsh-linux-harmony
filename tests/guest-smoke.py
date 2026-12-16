#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Measure actual ARM64 guest launches. Keep tokens and serial data out of logs."""
import base64
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
import time
import urllib.request


def boot(runner, library, disk, sample, timings):
    env = dict(os.environ, HARMOSAIL_DATA_DIR=str(disk.parent), HARMOSAIL_TEST_STARTER=disk.name,
               HARMOSAIL_TEST_MAX_RAM='1', LD_LIBRARY_PATH=str(library.parent)+':'+str(runner.parent))
    record = timings[sample] = {}
    def mark(key, start):
        record[key] = round((time.monotonic()-start)*1000)
        print(sample, key, 'verified', flush=True)

    start = time.monotonic()
    with subprocess.Popen([runner, library], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, bufsize=0, env=env) as proc:
        wire = bytearray()

        def send(op, ident='1', **args):
            proc.stdin.write(json.dumps(dict(op=op, id=ident, **args)).encode()+b'\n')

        def wait(kind, seconds, marker=None, phase='ready'):
            deadline = time.monotonic()+seconds
            output = bytearray()
            while time.monotonic() < deadline:
                if b'\n' not in wire:
                    if not select.select([proc.stdout], [], [], .5)[0]:
                        continue
                    data = os.read(proc.stdout.fileno(), 65536)
                    if not data:
                        raise RuntimeError('Guest stopped before '+kind)
                    wire.extend(data)
                    continue
                line, _, rest = wire.partition(b'\n')
                wire[:] = rest
                if b'\x1eHS1 ' not in line:
                    if b'Kernel panic' in line:
                        raise RuntimeError('Kernel panic before '+kind)
                    if kind == 'ready':
                        for signal in (b'starting /sbin/init', b'mounting', b'Permission denied',
                                       b'not found', b'Traceback', b'forwarding unavailable',
                                       b'error while loading shared libraries', b'Guest startup returned'):
                            if signal in line:
                                print('Boot checkpoint', signal.decode(), flush=True)
                    continue
                event = json.loads(line.partition(b'\x1eHS1 ')[2])
                if event['kind'] == 'error' or event.get('phase') == 'failed':
                    reason = event.get('reason', '')
                    if not re.fullmatch(r'(?:spawn_\d+|(?:exit_-?\d+|timeout)_[A-Za-z_]{0,32})', reason):
                        reason = 'request_rejected'
                    raise RuntimeError('Broker error during '+kind+' ('+reason+')')
                if event['kind'] != kind:
                    continue
                if kind == 'dsh' and event['phase'] != phase:
                    continue
                if marker:
                    output.extend(base64.b64decode(event['data']))
                    if b'UML_FAIL' in output:
                        raise RuntimeError('Guest command failed')
                    if marker not in output:
                        continue
                return event
            raise TimeoutError('Guest timed out at '+kind)

        def command(script):
            # Marker split across printf arguments to exclude terminal echo.
            script += ' && printf "UML_%s\\n" PASS || printf "UML_%s\\n" FAIL\r'
            send('write', data=base64.b64encode(script.encode()).decode())
            wait('output', 60, b'UML_PASS')

        def web(restart=False):
            prefix = 'restart_' if restart else ''
            sent = time.monotonic()
            send('restart_dsh' if restart else 'start_dsh', 'dsh')
            url = wait('dsh', 210)['url']
            mark(prefix+'service_ms', sent)
            assert url.startswith('http://127.0.0.1:8080/?token=')
            connected = time.monotonic()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor())
            try:
                with opener.open(url, timeout=30) as response:
                    assert response.status == 200 and 'token=' not in response.geturl()
                    assert b'<html' in response.read().lower()
            except Exception:
                raise RuntimeError('DSH loopback handoff failed') from None
            mark(prefix+'http_ms', connected)
            mark(prefix+'total_ms', sent if restart else start)
            return url

        try:
            wait('ready', 120)
            mark('linux_ms', start)
            token = web()
            send('system_info')
            info = wait('system_info', 15)['info']
            assert 'Alpine' in info['distribution'] and info['architecture'] == 'aarch64'
            send('open')
            wait('opened', 30)
            command('test "$(id -u)" != 0')
            check = """awk -v p="$p" '$1==p && $3>0 {ok=1} END{exit !ok}' /proc/harmosail_aot"""
            command('p=; for f in /proc/[0-9]*/exe; do if [ "$(readlink "$f")" = /usr/bin/node ]; '
                    'then p=${f%/exe}; p=${p##*/}; break; fi; done; '+check)
            print('DSH process entered AOT code', flush=True)
            for tool in ('git', 'curl', 'wget'):
                command(tool+' --version >/dev/null & p=$!; wait "$p" && '+check)
                print(tool, 'command and AOT entries verified', flush=True)
            if sample == 'first':
                assert web(True) != token
            send('stop_dsh', 'dsh')
            wait('dsh', 15, phase='stopped')
            command('sync')
        finally:
            proc.kill()
            proc.wait()


def main():
    runner, library, image, report = (Path(x).resolve() for x in sys.argv[1:])
    timings = {}
    with tempfile.TemporaryDirectory(dir=image.parent) as tmp:
        disk = Path(tmp)/'harmosail-vm-dsh-alpine.erofs'
        os.link(image, disk)
        for sample in ('first', 'reopen'):
            try:
                boot(runner, library, disk, sample, timings)
            finally:
                report.write_text(json.dumps(timings))


if __name__ == '__main__':
    main()
