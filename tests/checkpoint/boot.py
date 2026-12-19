# SPDX-License-Identifier: GPL-2.0-only
"""Restore a clean Web template against the isolated guest’s persistent home."""
import time

entered = time.monotonic()

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import subprocess as sp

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
    # A private fresh directory on tmpfs. Avoid loading tempfile, shutil
    # and random on every restore. Keep mkdtemp for the durable first save.
    logs = result.parent / ('checkpoint-log-' + os.urandom(12).hex())
    logs.mkdir(mode=0o700)
    log = logs / (action + '.log')
    cmd = [tool, action, '--no-default-config', '-v1', '-D', directory, '-o', log, *args]
    # CRIU 4.1.1's empty-range feature probe succeeds on UML, but scanning
    # the real mapping fails. Select its ordinary pagemap reader for dump.
    env = dict(os.environ)
    if action == 'dump':
        env['CRIU_FAULT'] = '135'  # FI_DONT_USE_PAGEMAP_SCAN on the pinned version
    before = os.times()
    with (logs / 'stderr').open('wb') as err:
        with sp.Popen(cmd, stdout=err, stderr=err, env=env) as proc:
            try:
                status = proc.wait(timeout=120)
            except sp.TimeoutExpired:
                proc.kill()
                raise
    record(action, status)
    # Read the exited process's slot before any further guest command.
    # Absence of diagnostics must not affect the restore decision.
    try:
        rows = Path('/proc/harmosail_aot').read_text().splitlines()[1:]
        hits = sum(int(count) for pid, _, count in map(str.split, rows) if pid == str(proc.pid))
    except (OSError, ValueError):
        hits = -1
    record('aot', hits)
    after = os.times()
    child_cpu = (after.children_user - before.children_user +
                 after.children_system - before.children_system)
    record('childcpu', round(child_cpu * 1000))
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
        time.sleep(.1 if proc else .025)
    record('timeout')
    return False


def wait_for_web():
    import http.client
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
def instance(command, home):
    user = pwd.getpwnam('dsh')
    env = dict(PATH='/usr/local/bin:/usr/bin:/bin', USER=user.pw_name, HOME=str(home),
               SHELL='/bin/bash', DSH_HOME=str(home / '.dsh'), LANG='C.UTF-8',
               DSH_TELEMETRY_DISABLED='1', NARB_DISABLE_NATIVE_CACHE='1', NODE_COMPILE_CACHE='/opt/dsh/v8-cache')
    with sp.Popen(command, env=env, start_new_session=True, cwd=home, user=user.pw_uid,
                  group=user.pw_gid, extra_groups=[], stdin=sp.DEVNULL, stdout=sp.DEVNULL,
                  stderr=sp.DEVNULL) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.kill()


def binding():
    # The host already separates disks by EROFS digest. Bind the template
    # to this guest kernel build and the installed experimental preload too.
    digest = hashlib.sha256()
    for path in (Path('/proc/version'), Path(__file__), Path(__file__).with_name('barrier.cjs')):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def inventory(image):
    return {p.name: p.stat().st_size for p in image.glob('*.img') if not p.is_symlink()}


def prepare(command, home, image):
    import tempfile
    reserve_pids(3000)
    # A hard stop before publication leaves an unreferenced staging directory.
    staging = Path(tempfile.mkdtemp(prefix='building-', dir=base))
    with instance(command, home) as child:
        if not wait_for(route / 'before', child, 180):
            return False
        with open(os.open(route / 'before', os.O_RDONLY | os.O_NOFOLLOW), 'rb') as src:
            proof = src.read(65)
        if not re.fullmatch(rb'[0-9a-f]{64}', proof):
            return False
        record('location', 'initialized')
        record('threads', len(list(Path(f'/proc/{child.pid}/task').iterdir())))
        (staging / 'proof').write_bytes(proof)
        record('prepared')
        if not invoke(staging, 'dump', '-t', str(child.pid), '--shell-job', '--file-locks'):
            return False
        child.wait(timeout=10)
    sizes = inventory(staging)
    if not sizes.get('inventory.img') or not any(k.startswith('pages-') for k in sizes):
        return False
    metadata = dict(binding=binding(), files=sizes, template=os.urandom(8).hex())
    (staging / 'saved').write_text(json.dumps(metadata))
    os.sync()
    staging.rename(image)
    os.sync()
    record('saved')
    return True


def restore(image, home):
    # The template and user home persist separately. Gate, broker, proof and
    # attempt marker all belong to this boot's tmpfs.
    if not (image / 'saved').is_file():
        record('no image')
        return False
    meta = json.loads((image / 'saved').read_text())
    if (meta.get('binding') != binding() or meta.get('files') != inventory(image)
            or not re.fullmatch('[a-f0-9]{16}', meta.get('template', ''))):
        record('invalid image')
        return False
    if os.path.lexists(route / 'after') or os.path.lexists(gate):
        record('stale proof')
        return False
    # Overlap CRIU with console startup. The JS thread cannot cross the
    # gate, mount the user home or publish a URL before the broker is ready.
    broker = route / 'broker'
    if os.path.lexists(broker) and not broker.is_socket():
        record('failure', 'BrokerType', 0)
        return False
    record('location', 'template-' + meta['template'])
    if not invoke(image, 'restore', '-d', '--shell-job', '--file-locks'):
        return False
    for _ in range(200):
        if broker.is_socket():
            break
        time.sleep(.05)
    else:
        record('failure', 'BrokerTimeout', 0)
        return False
    # The template was made against a new tmpfs directory. Expose the
    # persistent home only now, while the restored main thread is parked.
    # This mountpoint has a root-owned parent, outside the broker's directory.
    if sp.run(['mount', '-o', 'bind', '/home/dsh', home], timeout=10).returncode:
        record('failure', 'HomeMount', 0)
        return False
    record('location', 'home')
    gate.touch(exist_ok=False)
    try:
        if not wait_for(route / 'after', timeout=90):
            return False
    finally:
        gate.unlink(missing_ok=True)
    with open(os.open(route / 'after', os.O_RDONLY | os.O_NOFOLLOW), 'rb') as src:
        proof = src.read(65)
    ok = bool(re.fullmatch(rb'[0-9a-f]{64}', proof)) and proof == (image / 'proof').read_bytes()
    if not ok:
        record('proof', 0)
        return False
    record('location', 'memory')
    # Import the HTTP stack while Node reloads the persistent profile.
    import http.client
    if not wait_for(route / 'profile', timeout=60):
        record('failure', 'Profile', 0)
        return False
    with open(os.open(route / 'profile', os.O_RDONLY | os.O_NOFOLLOW), 'rb') as src:
        phase = src.read(10)
    if not re.fullmatch(rb'[0-9]{1,9}', phase):
        record('failure', 'ProfileFormat', 0)
        return False
    # Report only intervals from fixed tmpfs markers, not paths or wall time.
    start = (route / 'after').lstat().st_mtime_ns
    for name in ('theme', 'configured', 'reloaded'):
        if (route / name).is_dir():
            delta = ((route / name).lstat().st_mtime_ns - start) // 1_000_000
            if 0 <= delta <= 60_000:
                record('location', f'{name}-{delta}')
    record('location', 'profile-' + phase.decode())
    record('proof', 1)
    return wait_for_web()


def run():
    os.umask(0o077)
    result.touch(mode=0o644, exist_ok=False)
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
    record('imports', round((started - entered) * 1000))
    # Linux CLOCK_MONOTONIC starts at guest boot. Omit implausible values
    # on other hosts instead of exporting host uptime.
    if 0 <= entered < 180:
        record('prepython', round(entered * 1000))
    maps = Path('/proc/self/maps').read_text().splitlines()
    if os.sysconf('SC_PAGE_SIZE') != 4096 or not any(
            line.startswith('7ffffffff000-800000000000 r-xp ') and line.endswith('[sigpage]') for line in maps):
        record('unsupported layout')
        return
    # The first save probes the loader. Reopens run the same binary
    # directly and still require a successful restore and memory proof.
    if not (base / 'web').exists():
        if sp.run([tool, '--version'], capture_output=True, timeout=15).returncode:
            record('loader failed')
            return
        record('loader ok')
    if Path(__file__).with_name('profile-check.cjs').is_file():
        # Never send the synthetic account's requests to an external service.
        if sp.run(['/bin/busybox', 'route', 'del', 'default'], timeout=5).returncode:
            record('failure', 'Offline', 0)
            return
    web_experiment()


def reserve_pids(start):
    # Keep clear of early boot tasks on subsequent restores.
    try:
        Path('/proc/sys/kernel/ns_last_pid').write_text(str(start))
    except OSError as err:
        record('pid allocation', err.errno)


def web_experiment():
    patch = result.parent / 'checkpoint-workspace.yml'
    patch.write_text('- id: workspace-controller\n  config:\n    documentsDirectory: /home/dsh/Documents\n')
    patch.chmod(0o644)
    command = ['/usr/bin/node', '--require=/opt/checkpoint/barrier.cjs',
               '--require=/opt/dsh/web-cache.cjs', '/opt/dsh/node_modules/@deepseek-ai/dsh/lib/bin.js',
               'web', '--patch', str(patch), '--no-open', '--host', '10.0.2.15', '--port', '8080',
               '--public-url', 'http://127.0.0.1:8080', '--trusted-host', '127.0.0.1:8080']
    image = base / 'web'
    home = result.parent / 'checkpoint-home'
    user = pwd.getpwnam('dsh')
    home.mkdir(mode=0o700)
    os.chown(home, user.pw_uid, user.pw_gid)
    record('web')
    if image.exists() or prepare(command, home, image):
        restore(image, home)
    record('done')


if __name__ == '__main__':
    try:
        run()
    except Exception as error:
        record('failure', type(error).__name__, getattr(error, 'errno', 0))
