# SPDX-License-Identifier: GPL-2.0-only
"""One-shot checkpoint test on a dedicated, empty guest disk. No user input."""
from contextlib import contextmanager, nullcontext
import hashlib
import http.client
import os
from pathlib import Path
import pwd
import re
import subprocess as sp
import time

base = Path('/var/lib/dsh-checkpoint')
result = Path('/run/checkpoint-status')
gate = Path('/run/checkpoint-release')
route = Path('/run/checkpoint-web')
tool = '/opt/checkpoint/criu'
started = time.monotonic()


def record(*fields):
    with result.open('a') as out:
        print(round(1000 * (time.monotonic() - started)), *fields, file=out)


def invoke(directory, action, *args):
    log = directory / (action + '.log')
    cmd = [tool, action, '--no-default-config', '-v4', '-D', directory, '-o', log, *args]
    # CRIU 4.1.1's empty-range feature probe succeeds on UML, but scanning
    # the real mapping fails. Select its ordinary pagemap reader for dump.
    env = dict(os.environ)
    if action == 'dump':
        env['CRIU_FAULT'] = '135'  # FI_DONT_USE_PAGEMAP_SCAN on the pinned version
    with (directory / 'stderr').open('wb') as err:
        status = sp.run(cmd, stdout=err, stderr=err, env=env, timeout=120).returncode
    record(action, status)
    if status:
        # Only source file/line identifiers leave the root-only directory.
        text = log.read_text(errors='ignore') if log.exists() else ''
        for number in re.findall(r'delivering signal (\d+) si_code=', text)[-1:]:
            record('signal', int(number))
        for point in dict.fromkeys(re.findall(r'Error \(([\w/.-]+\.c:\d+)\)', text)):
            record('location', point)
        for needle in ['Permission denied', 'Operation not permitted', 'not supported',
                       'Function not implemented', 'Invalid argument', 'No such file',
                       'vdso', 'PTRACE', 'ghost file', 'mountpoint', 'netlink', 'pidfd',
                       'Bad address', 'No such device', 'Input/output error', 'Out of memory',
                       'No space left', 'No child processes', 'File exists', 'Bad file descriptor']:
            if any(needle in s and 'Error' in s for s in text.splitlines()):
                record('reason', needle)
        return False
    return True


def wait_for(path, proc=None, timeout=30):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if path.is_file():
            return True
        if proc and proc.poll() is not None:
            record('exit', proc.returncode)
            return False
        time.sleep(.1)
    record('timeout')
    return False


def boot_digest():
    return hashlib.sha256(Path('/proc/sys/kernel/random/boot_id').read_bytes()).digest()


def wait_for_web():
    # A restored JS stack can prove its identity before libuv starts listening.
    # Leave time for sync and the broker's 160 s handoff deadline.
    until = min(time.monotonic() + 90, started + 145)
    last_errno = 0
    pending_route = False
    while (remaining := until - time.monotonic()) > 0:
        client = http.client.HTTPConnection('10.0.2.15', 8080, timeout=min(3, remaining))
        try:
            client.request('GET', '/', headers={'Host': '127.0.0.1:8080'})
            status = client.getresponse().status
            # DSH binds before registering the fallback for /. During this
            # interval even the correct Host can receive a temporary 404.
            if status != 404:
                record('http', status)
                return status == 401
            pending_route = True
        except OSError as error:
            last_errno = error.errno or 0
        finally:
            client.close()
        time.sleep(.1)
    if pending_route:
        record('http', 404)
    record('failure', 'HttpTimeout', last_errno)
    for stage in ('returned', 'listening', 'connected'):
        if os.path.lexists(route / stage):
            record('location', stage)
    return False


@contextmanager
def instance(command, home, *, parked=False):
    user = pwd.getpwnam('dsh')
    home.mkdir(mode=0o700)
    os.chown(home, user.pw_uid, user.pw_gid)
    env = dict(PATH='/usr/local/bin:/usr/bin:/bin', USER=user.pw_name, HOME=str(home),
               SHELL='/bin/bash', DSH_HOME=str(home / '.dsh'), LANG='C.UTF-8',
               NARB_DISABLE_NATIVE_CACHE='1', NODE_COMPILE_CACHE='/opt/dsh/v8-cache')
    if parked:
        env['DSH_CHECKPOINT_PARK'] = '1'
    with sp.Popen(command, env=env, start_new_session=True, cwd=home, user=user.pw_uid,
                  group=user.pw_gid, extra_groups=[], stdin=sp.DEVNULL, stdout=sp.DEVNULL,
                  stderr=sp.DEVNULL) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.kill()


def probe(name, command, *, standby=False, parked=None):
    record(name)
    slot = name + '-next' if standby else name
    image = base / slot
    home = Path('/var/lib') / ('fixture-' + slot)
    options = ['--shell-job', '--file-locks']
    if not image.exists():
        image.mkdir(mode=0o700)
        with (instance(command, home) if parked is None else nullcontext(parked)) as child:
            if parked is not None:
                (result.parent / 'checkpoint-warmup').touch(exist_ok=False)
            if not wait_for(home / 'before', child, 180):
                return False
            with open(os.open(home / 'before', os.O_RDONLY | os.O_NOFOLLOW), 'rb') as src:
                proof = src.read(65)
            if not re.fullmatch(rb'[0-9a-f]{64}', proof):
                return False
            if name == 'web':
                record('location', 'initialized')
            (image / 'boot').write_bytes(boot_digest())
            record('threads', len(list(Path(f'/proc/{child.pid}/task').iterdir())))
            (image / 'proof').write_bytes(proof)
            record('prepared')
            if not invoke(image, 'dump', '-t', str(child.pid), *options):
                return False
            child.wait(timeout=10)
            os.sync()
            (image / 'saved').touch(exist_ok=False)
            os.sync()
            record('saved')
            return True
    if not (image / 'saved').is_file() or (image / 'consumed').exists():
        record('no image')
        return False
    if (image / 'boot').read_bytes() == boot_digest():
        record('same boot')
        return False
    if os.path.lexists(home / 'after') or gate.exists():
        record('stale proof')
        return False
    if name == 'web':
        # The late checkpoint can reach the relay before the console starts.
        for _ in range(200):
            if (route / 'broker').is_socket():
                break
            time.sleep(.05)
        else:
            record('failure', 'BrokerTimeout', 0)
            return False
    (image / 'saved').rename(image / 'consumed')
    os.sync()
    if not invoke(image, 'restore', '-d', *options):
        return False
    gate.touch()
    try:
        if not wait_for(home / 'after', timeout=90):
            return False
    finally:
        gate.unlink(missing_ok=True)
    # A restarted program would generate a different random value. The first
    # digest is also retained independently on the root-only side below.
    with open(os.open(home / 'after', os.O_RDONLY | os.O_NOFOLLOW), 'rb') as src:
        ok = src.read(65) == (image / 'proof').read_bytes()
    record('proof', int(ok))
    return ok and (name != 'web' or wait_for_web())


def run():
    os.umask(0o077)
    result.touch(mode=0o644)
    result.chmod(0o644)
    if not base.exists():
        base.mkdir(mode=0o700)
    if base.is_symlink() or base.stat().st_uid or base.stat().st_mode & 0o077:
        return
    os.chdir(base)
    if not Path('/sys/fs/cgroup/cgroup.controllers').exists():
        sp.run(['mount', '-t', 'cgroup2', 'none', '/sys/fs/cgroup'], timeout=8)
    user = pwd.getpwnam('dsh')
    route.mkdir(mode=0o700)
    os.chown(route, user.pw_uid, user.pw_gid)
    record('begin')
    maps = Path('/proc/self/maps').read_text().splitlines()
    if os.sysconf('SC_PAGE_SIZE') != 4096 or not any(
            line.startswith('7ffffffff000-800000000000 r-xp ') and line.endswith('[sigpage]') for line in maps):
        record('unsupported layout')
        return
    if sp.run([tool, '--version'], capture_output=True, timeout=15).returncode:
        record('loader failed')
        return
    record('loader ok')
    web_experiment()


def reserve_pids(start):
    # Leave early boot tasks and the already running Web instance alone.
    try:
        Path('/proc/sys/kernel/ns_last_pid').write_text(str(start))
    except OSError as err:
        record('pid allocation', err.errno)


def web_experiment():
    global result, started
    command = ['/usr/bin/node', '--require=/opt/checkpoint/barrier.cjs',
               '--require=/opt/dsh/web-cache.cjs', '/opt/dsh/node_modules/@deepseek-ai/dsh/lib/bin.js',
               'web', '--no-open', '--host', '10.0.2.15', '--port', '8080',
               '--public-url', 'http://127.0.0.1:8080', '--trusted-host', '127.0.0.1:8080']
    first = base / 'web'
    second = base / 'web-next'
    standby = (first / 'consumed').exists()
    restoring = (first / 'saved').is_file()
    if standby and not second.exists():
        record('no image')
        record('done')
        return
    if not first.exists():
        reserve_pids(3000)
    # Start Node near the beginning of the guest clock, just as on boot 1.
    # Loading the second DSH is gated on successful handoff of the first.
    home = Path('/var/lib') / 'fixture-web-next'
    prepare_next = restoring and not standby and not second.exists() and not home.exists()
    if prepare_next:
        reserve_pids(6000)
    with (instance(command, home, parked=True) if prepare_next else nullcontext()) as parked:
        ok = probe('web', command, standby=standby)
        os.sync()
        record('done')
        if not ok or parked is None:
            return
        time.sleep(30)
        result = result.with_name('checkpoint-next')
        result.touch(exist_ok=False)
        result.chmod(0o644)
        started = time.monotonic()
        record('begin')
        probe('web', command, standby=True, parked=parked)
        os.sync()
        record('done')


if __name__ == '__main__':
    try:
        run()
    except Exception as error:
        record('failure', type(error).__name__, getattr(error, 'errno', 0))
