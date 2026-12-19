# SPDX-License-Identifier: GPL-2.0-only
"""Single-use BusyBox and Node controls, run as PID 1 in an isolated test namespace."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import time

node = sys.argv[1:] == ['node']
name = 'hs-roundtrip-node-v4' if node else 'hs-roundtrip'
root = Path('/tmp') / name
store = Path.home() / ('.' + name)


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


def checkpoint(action, *args):
    env = {'PATH': '/usr/sbin:/usr/bin:/bin:/sbin'}
    if action == 'dump':
        env['CRIU_FAULT'] = '135'  # Same pagemap reader as boot.py.
    command = ['/opt/checkpoint/criu', action, '-D', root, '--unprivileged',
               '--no-default-config', '--shell-job', '--file-locks', *args,
               '-v4', '-o', root / 'log']
    result = sp.run(command, env=env, cwd=root, capture_output=True, timeout=80)
    if result.returncode:
        log = (root / 'log').read_text(errors='ignore')
        for number in re.findall(r'delivering signal (\d+) si_code=', log)[-1:]:
            print('HSBench SIGNAL', int(number), flush=True)
        for line in re.findall(r'Error \([\w/.-]+\.c:(\d+)\)', log)[-5:]:
            print('HSBench ERROR', int(line), flush=True)
        raise RuntimeError(action + ' failed')


def node_fixture():
    # musl prints the resolved file names. Only copy the fixed system Node
    # runtime, never user-provided modules or credentials.
    dest = root / 'runtime'
    dest.mkdir()
    env = {'PATH': '/usr/bin:/bin'}
    ldd = sp.run(['ldd', '/usr/bin/node'], capture_output=True, text=True, env=env, check=True)
    sources = {Path('/usr/bin/node'), Path('/lib/ld-musl-aarch64.so.1')}
    sources.update(Path(f) for f in re.findall(r'(/[\w./+~-]+)\s+\(', ldd.stdout + ldd.stderr))
    sources.update(Path('/usr/share/icu').rglob('icudt*l.dat'))
    for f in sources:
        shutil.copy(f, dest / f.name)
    env.update(HOME=str(root), NODE_ICU_DATA=str(dest), ICU_DATA=str(dest), UV_THREADPOOL_SIZE='1')
    script = '''
const fs = require('node:fs')
const key = require('node:crypto').randomBytes(32)
fs.writeFileSync('before', key)
// No timed waits here. The new kernel has a different clock origin.
let polls = 0
while (!fs.existsSync('go')) {
  if (++polls > 2000000) process.exit(1)
}
fs.writeFileSync('after', key)
'''
    return [dest / 'ld-musl-aarch64.so.1', '--library-path', dest, dest / 'node',
            '--v8-pool-size=1', '--single-threaded', '--disable-sigusr1', '-e', script], env


def busybox_fixture():
    # Only use tmpfs mappings, independent of the guest overlay mount IDs.
    shutil.copy('/lib/ld-musl-aarch64.so.1', root / 'ld')
    shutil.copy('/bin/busybox', root / 'busybox')
    program = ('x=$RANDOM$RANDOM$RANDOM$RANDOM; echo "$x" >before; '
               'while [ ! -f go ]; do :; done; echo "$x" >after')
    return [root / 'ld', root / 'busybox', 'sh', '-c', program], {'PATH': '/usr/bin:/bin'}


def save(boot):
    root.mkdir(mode=0o700)
    command, env = node_fixture() if node else busybox_fixture()
    with sp.Popen(command, cwd=root, env=env, start_new_session=True,
                  stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL) as child:
        try:
            before = root / 'before'
            for _ in range(400):
                if before.exists() or child.poll() is not None:
                    break
                time.sleep(.1)
            time.sleep(.2)
            data = before.read_bytes()
            if child.poll() is not None or not (len(data) == 32 if node else data.strip().isdigit()):
                raise RuntimeError('fixture failed')
            tasks = [int(f.name) for f in Path(f'/proc/{child.pid}/task').iterdir()]
            threads = len(tasks)
            if node:
                (root / 'last-task').write_text(str(max(tasks)))
            print('HSBench THREADS', threads, flush=True)
            if node and threads < 2:
                raise RuntimeError('expected worker threads')
            checkpoint('dump', '-t', str(child.pid))
            child.wait(timeout=4)
        finally:
            if child.poll() is None:
                child.kill()
    (root / 'proof').write_bytes(digest(before))
    before.unlink()
    (root / 'log').unlink(missing_ok=True)
    (root / 'boot').write_bytes(boot)
    shutil.copytree(root, store, ignore=shutil.ignore_patterns('runtime'))
    os.sync()
    (store / 'complete').touch(exist_ok=False)
    os.sync()


def claim(directory, boot):
    if directory.is_symlink() or directory.stat().st_mode & 0o077:
        raise RuntimeError('unsafe fixture')
    if (directory / 'boot').read_bytes() == boot:
        raise RuntimeError('restart the guest first')
    if any((directory / name).exists() for name in ('before', 'after', 'used', 'go')):
        raise RuntimeError('stale fixture')
    (directory / 'complete').rename(directory / 'used')
    os.sync()


def restore(boot):
    claim(store, boot)
    shutil.copytree(store, root)
    if node:
        node_fixture()
        reserve_ids(int((root / 'last-task').read_text()))
    else:
        # Single-threaded BusyBox images predate the last-task field.
        sp.run(['/bin/true'], check=True)
    checkpoint('restore', '-d', '--pidfile', root / 'pid')
    (root / 'go').touch(exist_ok=False)
    pid = int((root / 'pid').read_text())
    for _ in range(1200):
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            print('HSBench EXIT', status, flush=True)
            if status or digest(root / 'after') != (store / 'proof').read_bytes():
                raise RuntimeError('failed proof')
            return
        time.sleep(.025)
    raise TimeoutError('missing proof')


def reserve_ids(last):
    # In a new PID namespace the restore helper can occupy the ID of
    # either the old leader or a worker. Leave all of them free.
    if not 1 < last < 64:
        raise RuntimeError('unexpected task range')
    for _ in range(64):
        with sp.Popen(['/bin/true']) as child:
            if child.wait() != 0:
                raise RuntimeError('fixture setup failed')
            if child.pid >= last:
                break
    else:
        raise RuntimeError('could not reserve fixture IDs')


def main():
    if sys.argv[1:] and not node:
        raise ValueError('only the optional node argument is supported')
    if os.getpid() != 1 or not Path('/run/checkpoint-status').is_file():
        raise RuntimeError('requires an isolated PID namespace in the test image')
    os.umask(0o077)
    sp.run(['/sbin/ifconfig', 'lo', '127.0.0.1', 'up'], check=True)
    boot = digest(Path('/proc/sys/kernel/random/boot_id'))
    start = time.monotonic()
    if store.exists():
        restore(boot)
        result = 'VERIFIED'
    else:
        save(boot)
        result = 'SAVED'
    print('HSBench', result, round(1000 * (time.monotonic() - start)), flush=True)


if __name__ == '__main__':
    main()
