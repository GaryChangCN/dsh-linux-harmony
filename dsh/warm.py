# SPDX-License-Identifier: GPL-2.0-only
"""Precompile the actual web graph in a disposable, offline ARM64 home."""
import os
from pathlib import Path
import signal
import time
import urllib.request
from unittest.mock import patch
import dsh_service as service

cmd = ['127.0.0.1' if x == '10.0.2.15' else x for x in service.COMMAND]
with patch.object(service, 'COMMAND', cmd):
    dsh = service.DshService(lambda *args, **kwargs: None)
    dsh.start()
    try:
        for _ in range(600):
            dsh.poll()
            if not dsh.process:
                raise RuntimeError('Web service exited during precompile')
            if dsh.url:
                opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
                with opener.open(dsh.url, timeout=10) as response:
                    assert response.status == 200 and 'token=' not in response.geturl()
                time.sleep(2)
                break
            time.sleep(.1)
        else:
            raise RuntimeError('Web precompile timed out')
    finally:
        dsh.close()
assert sum(p.is_file() for p in Path('/opt/dsh/v8-cache').rglob('*')) > 50
