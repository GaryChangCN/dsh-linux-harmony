#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Use the real ARM64 carrier with a disposable overlay. Do not log the serial token."""
import base64
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time
import urllib.request

runner, library, image = (Path(x).resolve() for x in sys.argv[1:])
with tempfile.TemporaryDirectory(dir=image.parent) as tmp:
    disk = Path(tmp)/'harmosail-vm-dsh-alpine.erofs'
    os.link(image, disk)
    env = dict(os.environ, HARMOSAIL_DATA_DIR=tmp, HARMOSAIL_TEST_STARTER=disk.name,
               HARMOSAIL_TEST_MAX_RAM='1', LD_LIBRARY_PATH=str(library.parent))
    with subprocess.Popen([runner, library], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, bufsize=0, env=env) as proc:
        wire = bytearray()

        def send(op, ident='1', **args):
            proc.stdin.write(json.dumps(dict(op=op, id=ident, **args)).encode()+b'\n')

        def wait(kind, seconds, marker=None):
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
                    continue
                event = json.loads(line.partition(b'\x1eHS1 ')[2])
                if event['kind'] == 'error' or event.get('phase') == 'failed':
                    raise RuntimeError('Broker error during '+kind)
                if event['kind'] != kind:
                    continue
                if kind == 'dsh' and event['phase'] != 'ready':
                    continue
                if marker:
                    output.extend(base64.b64decode(event['data']))
                    if marker not in output:
                        continue
                return event
            raise TimeoutError('Guest timed out at '+kind)

        try:
            wait('ready', 120)
            send('system_info')
            info = wait('system_info', 15)['info']
            assert 'Alpine' in info['distribution'] and info['architecture'] == 'aarch64'
            send('open')
            wait('opened', 30)
            # Split marker so terminal echo cannot satisfy the assertion.
            command = ('test "$(id -u)" != 0 && git --version && wget --version && curl --version && '
                       'grep -q "^[0-9]" /proc/harmosail_aot && printf "UML_%s\\n" PASS\r')
            send('write', data=base64.b64encode(command.encode()).decode())
            wait('output', 60, b'UML_PASS')
            print('Alpine, PTY, Git, Wget, curl and guest AOT entries verified', flush=True)
            send('start_dsh', 'dsh')
            url = wait('dsh', 210)['url']
            assert url.startswith('http://127.0.0.1:8080/?token=')
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor())
            with opener.open(url, timeout=30) as response:
                assert response.status == 200 and 'token=' not in response.geturl()
            print('Verified forwarded local DSH Web session')
        finally:
            proc.kill()
            proc.wait()
