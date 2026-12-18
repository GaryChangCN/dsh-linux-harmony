# SPDX-License-Identifier: GPL-2.0-only
"""Single-use BusyBox control, run as PID 1 in an isolated test namespace."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess as sp
import time

root = Path('/tmp/hs-roundtrip')
store = Path.home() / '.hs-roundtrip'


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


def checkpoint(action, *args):
    env = {'PATH': '/usr/sbin:/usr/bin:/bin:/sbin'}
    if action == 'dump':
        env['CRIU_FAULT'] = '135'  # Same pagemap reader as boot.py.
    sp.run(['/opt/checkpoint/criu', action, '-D', root, '--unprivileged',
            '--no-default-config', '--shell-job', '--file-locks', *args,
            '-o', root / 'log'], env=env, cwd=root, capture_output=True,
           timeout=80, check=True)


def save(boot):
    root.mkdir(mode=0o700)
    # Only use tmpfs mappings, independent of the guest overlay mount IDs.
    shutil.copy('/lib/ld-musl-aarch64.so.1', root / 'ld')
    shutil.copy('/bin/busybox', root / 'busybox')
    program = ('x=$RANDOM$RANDOM$RANDOM$RANDOM; echo "$x" >before; '
               'while [ ! -f go ]; do :; done; echo "$x" >after')
    with sp.Popen([root / 'ld', root / 'busybox', 'sh', '-c', program],
                  cwd=root, env={'PATH': '/usr/bin:/bin'}, start_new_session=True,
                  stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL) as child:
        try:
            time.sleep(.6)
            before = root / 'before'
            if child.poll() is not None or not before.read_bytes().strip().isdigit():
                raise RuntimeError('fixture failed')
            checkpoint('dump', '-t', str(child.pid))
            child.wait(timeout=4)
        finally:
            if child.poll() is None:
                child.kill()
    (root / 'proof').write_bytes(digest(before))
    before.unlink()
    (root / 'log').unlink(missing_ok=True)
    (root / 'boot').write_bytes(boot)
    shutil.copytree(root, store)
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
    # Consume the former child's PID so the restore helper cannot occupy it.
    sp.run(['/bin/true'], check=True)
    checkpoint('restore', '-d', '--pidfile', root / 'pid')
    (root / 'go').touch(exist_ok=False)
    pid = int((root / 'pid').read_text())
    for _ in range(100):
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            if status or digest(root / 'after') != (store / 'proof').read_bytes():
                raise RuntimeError('failed proof')
            return
        time.sleep(.025)
    raise TimeoutError('missing proof')


def main():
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
