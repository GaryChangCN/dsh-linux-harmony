#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Native ARM64 control test, independent of UML. Only return aggregate counters."""
from pathlib import Path
import json
import os
import re
import signal
import subprocess
import tempfile
import time
import urllib.request
import dsh_service as service


def sample(mode):
    with tempfile.TemporaryDirectory(dir='/tmp') as app:
        home = Path(app)
        command = ['127.0.0.1' if arg == '10.0.2.15' else arg for arg in service.COMMAND]
        # Use the same workspace override as the app. Start with an empty user profile.
        profile = service.DshService(lambda *_: None, home)
        overlay = home/'workspace.yml'
        overlay.write_text('- id: workspace-controller\n  config:\n    documentsDirectory: ' +
                           json.dumps(str(profile.documents)) + '\n')
        command[2:2] = ['--patch', str(overlay)]
        env = dict(os.environ, HOME=app, DSH_HOME=str(home/'.dsh'), NO_COLOR='1')
        if mode == 'audit':
            env['NODE_DEBUG_NATIVE'] = 'COMPILE_CACHE'
        elif mode == 'uncached':
            env['NODE_DISABLE_COMPILE_CACHE'] = '1'
        elif mode == 'pool2':
            env['UV_THREADPOOL_SIZE'] = '2'
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor())
        start = time.monotonic()
        with subprocess.Popen(command, cwd=profile.root, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True) as proc:
            accepted = rejected = 0
            try:
                for line in proc.stdout:
                    accepted += line.count(b'was accepted')
                    rejected += line.count(b'was rejected')
                    url = re.search(rb'http://127\.0\.0\.1:8080/\?token=[A-Za-z0-9_-]+', line)
                    if not url:
                        continue
                    with opener.open(url[0].decode(), timeout=15) as res:
                        assert res.status == 200 and 'token=' not in res.geturl() and b'<html' in res.read().lower()
                    if mode == 'audit':
                        assert accepted > 50
                        return dict(accepted=accepted, rejected=rejected)
                    return round((time.monotonic()-start)*1000)
                raise RuntimeError('No service URL')
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


if __name__ == '__main__':
    data = {'audit': sample('audit')}
    modes = ['uncached', 'cached', 'pool2']
    for order in (modes, modes[1:]+modes[:1], modes[2:]+modes[:2]):
        for mode in order:
            data.setdefault(mode, []).append(sample(mode))
    print(json.dumps({'alpine_native_ms': data}))
