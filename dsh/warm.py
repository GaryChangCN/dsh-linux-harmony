# SPDX-License-Identifier: GPL-2.0-only
"""Precompile the actual web graph in a disposable, offline ARM64 home."""
import json
import os
import subprocess
import re
from pathlib import Path
import time
import urllib.request
from unittest.mock import patch
import dsh_service as service

cmd = ['127.0.0.1' if x == '10.0.2.15' else x for x in service.COMMAND]
with patch.object(service, 'COMMAND', cmd):
    dsh = service.DshService(lambda *args, **kwargs: None)
    dsh.start()
    # Only synthetic offline image builds reach this code. Never log addresses
    # or arbitrary CLI output from the user's guest.
    def report():
        for line in history.decode(errors='replace').splitlines()[-30:]:
            if re.search(r'error|exception|not found|denied|failed|cannot', line, re.I):
                print(re.sub(r'https?://\S+|[A-Za-z0-9_=-]{24,}', '[redacted]', line[:240]))

    history = bytearray()
    if dsh.process:
        stream = dsh.process.stdout
        class Capture:
            def read(self, size):
                data = stream.read(size)
                if data:
                    history.extend(data)
                    del history[:-32768]
                return data
            def close(self):
                stream.close()
        dsh.process.stdout = Capture()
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
    except Exception:
        report()
        raise
    finally:
        dsh.close()
assert sum(p.is_file() for p in Path('/opt/dsh/v8-cache').rglob('*')) > 50

imports = json.loads(Path('/opt/dsh/v8-cache/web-imports.json').read_text())
assert len(imports) > 100
root = Path('/opt/dsh/node_modules')
for path in set(imports.values()) - {None}:
    module = (root/path).resolve(strict=True)
    assert module.is_relative_to(root) and module.is_file()
print('Indexed built-in Web imports:', len(imports))

# NODE_OPTIONS loads warm.cjs, which only records the Web entry point's imports.
with Path(__file__).with_name('warm-late.mjs').open('rb') as late:
    subprocess.run(['node', '--input-type=module', '-'], check=True, stdin=late,
                   cwd=root.parent, env=dict(os.environ, NODE_COMPILE_CACHE=str(root.parent/'v8-cache')))
