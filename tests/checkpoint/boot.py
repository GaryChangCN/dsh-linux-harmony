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

base = Path('/var/lib/dsh-checkpoint')
result = Path('/run/checkpoint-status')
gate = Path('/run/checkpoint-release')
route = Path('/run/checkpoint-web')
tool = '/opt/checkpoint/criu'
beta = Path(__file__).with_name('beta').is_file()
mobile_profile = Path('/opt/dsh/mobile.yml')
profile_check = Path(__file__).with_name('profile-check.cjs').is_file()
started = time.monotonic()


def record(*fields):
    with result.open('a') as out:
        print(round(1000 * (time.monotonic() - started)), *fields, file=out)


def run_tool(argv, timeout, *, log=None, env=None):
    # All warm-path tools are fixed guest binaries. No shell, PATH lookup or
    # inherited pipes. Keep subprocess (UID handling) for the cold Web launch.
    actions = []
    if log is not None:
        actions = [(os.POSIX_SPAWN_DUP2, log.fileno(), fd) for fd in (1, 2)]
    pid = os.posix_spawn(argv[0], list(map(os.fspath, argv)), os.environ if env is None else env, file_actions=actions)
    deadline = time.monotonic() + timeout
    try:
        while True:
            child, status = os.waitpid(pid, os.WNOHANG)
            if child:
                return pid, os.waitstatus_to_exitcode(status)
            if time.monotonic() >= deadline:
                raise TimeoutError('guest tool deadline')
            time.sleep(.01)
    except ChildProcessError:
        raise
    except BaseException:
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass
        os.waitpid(pid, 0)
        raise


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
        pid, status = run_tool(cmd, 120, log=err, env=env)
    record(action, status)
    # Read the exited process's slot before any further guest command.
    # Absence of diagnostics must not affect the restore decision.
    try:
        rows = Path('/proc/harmosail_aot').read_text().splitlines()[1:]
        hits = sum(int(count) for task, _, count in map(str.split, rows) if task == str(pid))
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
        if beta and path == route / 'profile' and os.path.lexists(route / 'profile-error'):
            return False
        if proc and proc.poll() is not None:
            record('exit', proc.returncode)
            return False
        time.sleep(.1 if proc else .025)
    record('timeout')
    return False


def probe(timeout, address='10.0.2.15'):
    # Plain HTTP/1.x on the guest's numeric address only. No resolver, TLS,
    # redirect, cookies or external proxy. Never log or forward response text.
    import socket
    deadline = time.monotonic() + timeout
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as conn:
        conn.settimeout(timeout)
        conn.connect((address, 8080))
        conn.sendall(b'GET / HTTP/1.1\r\nHost: 127.0.0.1:8080\r\nConnection: close\r\n\r\n')
        buf = bytearray()
        while b'\r\n\r\n' not in buf:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or len(buf) >= 16384:
                raise TimeoutError('incomplete local HTTP headers')
            conn.settimeout(remaining)
            block = conn.recv(min(4096, 16384 - len(buf)))
            if not block:
                raise ConnectionError('short local response')
            buf.extend(block)
    lines = bytes(buf).partition(b'\r\n\r\n')[0].split(b'\r\n')
    status = re.fullmatch(rb'HTTP/1\.[01] ([1-5][0-9]{2}) [ -~]*', lines[0])
    if not status or any(not re.fullmatch(rb'[-A-Za-z0-9_]+:[\t -~]*', line) for line in lines[1:]):
        raise ValueError('invalid local HTTP response')
    return int(status[1])


def wait_for_web():
    # A restored JS stack can prove its identity before libuv starts listening.
    # Leave time for sync and the broker's 160 s handoff deadline.
    # At this point even a full profile reload has finished. Beta has a
    # cold fallback, so don't spend another 90 s on a dead listener.
    until = min(time.monotonic() + (12 if beta else 90), started + 145)
    last_errno = 0
    pending_route = False
    while (remaining := until - time.monotonic()) > 0:
        if beta and (route / 'listen-error').is_dir():
            record('failure', 'Listen', 0)
            return False
        try:
            status = probe(min(3, remaining))
            # DSH binds before registering the fallback for /. During this
            # interval even the correct Host can receive a temporary 404.
            if status == 401 and beta and not (route / 'connected').is_dir():
                # An HTTP listener alone cannot hand off the fresh login
                # URL. Wait for the restored relay within the same budget.
                time.sleep(.05)
                continue
            if status != 404:
                record('http', status)
                return status == 401
            pending_route = True
        except OSError as error:
            last_errno = error.errno or 0
        time.sleep(.05)
    if pending_route:
        record('http', 404)
    record('failure', 'HttpTimeout', last_errno)
    for stage in ('returned', 'listening', 'connected'):
        if os.path.lexists(route / stage):
            record('location', stage)
    return False


@contextmanager
def instance(command, home):
    import subprocess as sp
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
    # The Beta home survives upgrades. Never reuse a template made with
    # another root filesystem, kernel build or preload.
    digest = hashlib.sha256()
    for path in (Path('/proc/version'), Path(__file__), Path(__file__).with_name('barrier.cjs')):
        digest.update(path.read_bytes())
    if beta:
        digest.update(Path(__file__).with_name('beta').read_bytes())
        digest.update(mobile_profile.read_bytes())
    return digest.hexdigest()


def template():
    return base / ('web-' + binding() if beta else 'web')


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


def prefetch_pages(image, files):
    # Start reading the main memory image while CRIU loads its libraries
    # and metadata. Advice is optional and must not change restore semantics.
    if not hasattr(os, 'posix_fadvise'):
        return
    pages = [name for name in files if re.fullmatch(r'pages-[0-9]+\.img', name) and files[name] > 0]
    if not pages:
        return
    name = max(pages, key=files.get)
    try:
        fd = os.open(image / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            os.posix_fadvise(fd, 0, min(files[name], 16 * 1024 * 1024), os.POSIX_FADV_WILLNEED)
        finally:
            os.close(fd)
    except OSError:
        pass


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
    prefetch_pages(image, meta['files'])
    options = ['-d', '--shell-job', '--file-locks']
    if beta:
        options.extend(['--pidfile', result.parent / 'checkpoint-pid'])
    if not invoke(image, 'restore', *options):
        return False
    if beta:
        # Require a usable supervisor PID before exposing the real home.
        # The unprivileged relay needs read access on service restarts.
        pidfile = result.parent / 'checkpoint-pid'
        if int(pidfile.read_text()) < 2:
            return False
        pidfile.chmod(0o644)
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
    if run_tool(['/bin/busybox', 'mount', '-o', 'bind', '/home/dsh', home], 10)[1]:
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
    # Preload the socket module while the guest reloads the profile.
    import socket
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


def setup_ready():
    clocks = os.environ.pop('DSH_INIT_TIMES', None)
    if clocks is None:  # Older experimental images launch after networking.
        return True
    if not wait_for(result.parent / 'checkpoint-setup', timeout=10):
        record('failure', 'SetupTimeout', 0)
        return False
    if re.fullmatch(r'[0-9]{1,3}[.][0-9]{2} [0-9]{1,3}[.][0-9]{2}', clocks):
        proc, launch = map(float, clocks.split())
        if 0 <= proc <= launch <= entered < 180:
            record('procms', round(proc * 1000))
            record('launchms', round(launch * 1000))
    return True


def run():
    os.umask(0o077)
    result.touch(mode=0o644, exist_ok=False)
    result.chmod(0o644)
    if not setup_ready():
        return
    if not base.exists():
        base.mkdir(mode=0o700)
    if base.is_symlink() or base.stat().st_uid or base.stat().st_mode & 0o077:
        return
    os.chdir(base)
    if not Path('/sys/fs/cgroup/cgroup.controllers').exists():
        run_tool(['/bin/busybox', 'mount', '-t', 'cgroup2', 'none', '/sys/fs/cgroup'], 8)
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
    if not template().exists():
        if run_tool([tool, '--version'], 15)[1]:
            record('loader failed')
            return
        record('loader ok')
    if profile_check:
        # Never send the synthetic account's requests to an external service.
        if run_tool(['/bin/busybox', 'route', 'del', 'default'], 5)[1]:
            record('failure', 'Offline', 0)
            return
    return web_experiment()


def reserve_pids(start):
    # Keep clear of early boot tasks on subsequent restores.
    try:
        Path('/proc/sys/kernel/ns_last_pid').write_text(str(start))
    except OSError as err:
        record('pid allocation', err.errno)


def workspace_patch():
    patch = result.parent / 'checkpoint-workspace.yml'
    with patch.open('x') as out:
        out.write('- id: workspace-controller\n  config:\n    documentsDirectory: /home/dsh/Documents\n')
        if beta:
            out.write(mobile_profile.read_text())
    patch.chmod(0o644)
    return patch


def web_experiment():
    patch = workspace_patch()
    command = ['/usr/bin/node', '--require=/opt/checkpoint/barrier.cjs',
               '--require=/opt/dsh/web-cache.cjs', '/opt/dsh/node_modules/@deepseek-ai/dsh/lib/bin.js',
               'web', '--patch', str(patch), '--no-open', '--host', '10.0.2.15', '--port', '8080',
               '--public-url', 'http://127.0.0.1:8080', '--trusted-host', '127.0.0.1:8080']
    # A package update may change the kernel or preload. Only the blank
    # template is versioned. The persistent user home never changes.
    image = template()
    home = result.parent / 'checkpoint-home'
    user = pwd.getpwnam('dsh')
    home.mkdir(mode=0o700)
    os.chown(home, user.pw_uid, user.pw_gid)
    record('web')
    if beta and os.path.lexists('/home/dsh/.dsh/.disable-checkpoint'):
        record('location', 'disabled')
        return False
    return (image.exists() or prepare(command, home, image)) and restore(image, home)


def wait_stopped(pid):
    # The official CLI itself allows 5 s for disposal. Its timer and the
    # close notification can both be delayed under guest scheduling.
    if pid < 2:
        return False
    deadline = time.monotonic() + 15
    proc = Path('/proc') / str(pid)
    while True:
        try:
            proc.stat()
        except FileNotFoundError:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(.05)


def stop_restored():
    # Never signal a PID supplied by the terminal user. CRIU writes its
    # pidfile in the root-owned tmpfs. Check the exact restored process
    # before asking it to exit, and never launch a second writer on timeout.
    pidfile = result.parent / 'checkpoint-pid'
    try:
        pid = int(pidfile.read_text())
    except FileNotFoundError:
        return not os.path.lexists(route / 'after')
    if pid < 2:
        return False
    import signal
    proc = Path('/proc') / str(pid)
    try:
        argv = (proc/'cmdline').read_bytes().split(b'\0')
        if (proc.stat().st_uid != pwd.getpwnam('dsh').pw_uid or
                argv[:2] != [b'/usr/bin/node', b'--require=/opt/checkpoint/barrier.cjs']):
            return False
        os.kill(pid, signal.SIGTERM)
    except (FileNotFoundError, ProcessLookupError):
        return True
    return wait_stopped(pid)


def allow_cold():
    if not beta or profile_check:
        return False
    if not stop_restored():
        record('failure', 'StillRunning', 0)
        return False
    # A rejected profile must not be replaced by fresh defaults. Report it
    # separately from an unusable snapshot or a lost HTTP listener.
    if os.path.lexists(route / 'profile-error'):
        record('failure', 'ProfileRejected', 0)
        return False
    if not (result.parent / 'checkpoint-workspace.yml').is_file():
        workspace_patch()
    return True


def main():
    ok = False
    try:
        if beta and profile_check:
            raise RuntimeError('conflicting build modes')
        ok = run()
    except Exception as error:
        record('failure', type(error).__name__, getattr(error, 'errno', 0) or 0)
    if not ok and beta:
        try:
            if allow_cold():
                record('cold')
        except (OSError, ValueError, KeyError):
            record('failure', 'Cleanup', 0)
    record('done')


if __name__ == '__main__':
    main()
