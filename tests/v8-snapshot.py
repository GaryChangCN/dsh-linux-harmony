#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline experiment on a prepared DSH installation. No user profile or model."""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
from threading import Timer
import urllib.request

BOOTSTRAP = """
const lookup = JSON.parse(require('node:fs').readFileSync(process.argv[2], 'utf8'))
for (const name of ['path','util','assert','url','events','buffer','stream','string_decoder','os','querystring'])
  require('node:' + name)
require('node:v8').startupSnapshot.addDeserializeCallback(() => { globalThis.__index = lookup })
"""
ADDRESS = '127.0.0.1:8181'
ORIGIN = 'http://' + ADDRESS


def elapsed(start):
    return round(1000 * (time.monotonic() - start))


def build(directory, env, blob, *args):
    start = time.monotonic()
    result = subprocess.run(['node', blob, '--build-snapshot', *args], cwd=directory, env=env,
                            capture_output=True, timeout=120)
    print(json.dumps(dict(build_ms=elapsed(start), exit=result.returncode,
                          esm_error=b'Cannot use import' in result.stderr)), flush=True)
    return result.returncode


def sample(cmd, env, home):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor())
    start = time.monotonic()
    with subprocess.Popen(cmd, env=env, cwd=home, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          stdin=subprocess.DEVNULL, start_new_session=True) as proc:
        def terminate():
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)

        timeout = Timer(240, terminate)
        timeout.start()
        try:
            for line in proc.stdout:
                url = re.search(rb'http://127\.0\.0\.1:8181/\?token=[\w-]+', line)
                if not url:
                    continue
                ready = elapsed(start)
                try:
                    with opener.open(url[0].decode(), timeout=40) as res:
                        if res.status != 200 or 'token=' in res.geturl() or b'<html' not in res.read().lower():
                            raise ValueError()
                except Exception:
                    raise RuntimeError('Local page check failed') from None
                return dict(ready_ms=ready, html_ms=elapsed(start))
            raise RuntimeError('Service exited before readiness')
        finally:
            timeout.cancel()
            timeout.join()
            terminate()
            proc.wait()


def run(root, tmp):
    env = dict(PATH=os.environ['PATH'], HOME=str(tmp), DSH_HOME=str(tmp / '.dsh'),
               USER='dsh', SHELL='/bin/bash', NO_COLOR='1', NARB_DISABLE_NATIVE_CACHE='1')
    cli = root / 'node_modules/@deepseek-ai/dsh/lib/bin.js'
    blob = '--snapshot-blob=' + str(tmp / 'init.blob')
    build(tmp, env, '--snapshot-blob=' + str(tmp / 'cli.blob'), cli)
    (tmp / 'init.cjs').write_text(BOOTSTRAP)
    if build(tmp, env, blob, 'init.cjs', root / 'v8-cache/web-imports.json'):
        raise RuntimeError('Index snapshot failed')
    print(json.dumps(dict(blob_bytes=(tmp / 'init.blob').stat().st_size)), flush=True)
    code = (root / 'web-cache.cjs').read_text()
    marker = 'const entries = JSON.parse'
    if code.count(marker) != 1:
        raise RuntimeError('Review the Web preload before benchmarking')
    code = code.replace(marker, '''if (process.execArgv.some(a => a.startsWith('--snapshot-blob=')) && !globalThis.__index)
    throw new Error('Missing snapshot index')
  const entries = globalThis.__index || JSON.parse''')
    (tmp / 'preload.cjs').write_text(code.replace('__dirname', json.dumps(str(root))))
    for snapshot in (True, False, False, True):
        with tempfile.TemporaryDirectory(dir=tmp) as home:
            env.update(HOME=home, DSH_HOME=home + '/.dsh', NODE_COMPILE_CACHE=str(root / 'v8-cache'))
            command = ['node'] + ([blob] if snapshot else []) + [
                '--require=' + str(tmp / 'preload.cjs'), cli, 'web', '--no-open', '--host', '127.0.0.1',
                '--port', '8181', '--public-url', ORIGIN, '--trusted-host', ADDRESS]
            print(json.dumps(dict(snapshot=snapshot, **sample(command, env, home))), flush=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        run(Path(sys.argv[1] if len(sys.argv) > 1 else '/opt/dsh').resolve(), Path(temp))
