#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Measure actual ARM64 guest launches. Keep tokens and serial data out of logs."""
import base64
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request


def checkpoint_diagnostics(data):
    # Only fixed status labels, numeric results and CRIU source locations.
    pattern = (rb'(\d+) (begin|loader (?:ok|failed)|unsupported layout|web|timeout|done|'
               rb'no image|stale proof|same boot|prepared|saved|(?:threads|signal|dump|restore|'
               rb'proof|http|exit|pid allocation|imports|prepython|procms|launchms|childcpu|aot) -?\d+|failure [A-Za-z]+ \d+|'
               rb'location (?:initialized|returned|listening|connected|[a-zA-Z0-9_./-]+\.c:\d+))')
    return [match[0].decode() for line in data.splitlines() if (match := re.fullmatch(pattern, line))]


def checkpoint_events(data, saving, phase=0):
    # Never accept a new preparation on a supposed warm start.
    events = {}
    for line in data.splitlines():
        match = re.fullmatch(rb'(\d+) (location initialized|threads \d+|prepared|dump 0|saved|'
                             rb'location template-[a-f0-9]{16}|restore 0|location home|location memory|'
                             rb'location profile-\d+|proof 1|http 401|done)', line)
        if match:
            tag = match[2].decode()
            if tag in events:
                raise RuntimeError('Duplicate checkpoint event')
            events[tag] = int(match[1])
    tags = list(events)
    if saving:
        if len(tags) != 13 or not re.fullmatch(r'threads [1-9]\d+', tags[1]):
            raise RuntimeError('Missing initialized multithreaded checkpoint')
        if tags[:5] != ['location initialized', tags[1], 'prepared', 'dump 0', 'saved']:
            raise RuntimeError('Incomplete checkpoint save')
        tags = tags[5:]
    if (len(tags) != 8 or not tags[0].startswith('location template-')
            or tags[1:] != ['restore 0', 'location home', 'location memory', f'location profile-{phase}',
                           'proof 1', 'http 401', 'done']
            or list(events.values()) != sorted(events.values())):
        raise RuntimeError('Incomplete checkpoint restore')
    return events


# The five timed reopens must preserve the edits made during phases 1–3.
PROFILE_PHASES = (1, 2, 3, 0, 0, 0, 0, 0, 4)


def boot(runner, library, disk, sample, timings, checkpoint=False, phase=0, next_phase=None, beta=False):
    env = dict(os.environ, HARMOSAIL_DATA_DIR=str(disk.parent), HARMOSAIL_TEST_STARTER=disk.name,
               HARMOSAIL_TEST_MAX_RAM='1', LD_LIBRARY_PATH=str(library.parent)+':'+str(runner.parent))
    record = timings[sample] = {}
    def mark(key, start):
        record[key] = round((time.monotonic()-start)*1000)
        print(sample, key, 'verified', flush=True)

    start = time.monotonic()
    with subprocess.Popen([runner, library], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, bufsize=0, env=env) as proc:
        wire = bytearray()

        def send(op, ident='1', **args):
            proc.stdin.write(json.dumps(dict(op=op, id=ident, **args)).encode()+b'\n')

        def wait(kind, seconds, marker=None, phase='ready'):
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
                    if kind == 'ready':
                        for signal in (b'starting /sbin/init', b'mounting', b'Permission denied',
                                       b'not found', b'Traceback', b'forwarding unavailable',
                                       b'error while loading shared libraries', b'Guest startup returned'):
                            if signal in line:
                                print('Boot checkpoint', signal.decode(), flush=True)
                    continue
                event = json.loads(line.partition(b'\x1eHS1 ')[2])
                if event['kind'] == 'error' or event.get('phase') == 'failed':
                    reason = event.get('reason', '')
                    if not re.fullmatch(r'(?:spawn_\d+|(?:exit_-?\d+|timeout)_[A-Za-z_]{0,32})', reason):
                        reason = 'request_rejected'
                    raise RuntimeError('Broker error during '+kind+' ('+reason+')')
                if event['kind'] != kind:
                    continue
                if kind == 'dsh' and event['phase'] != phase:
                    continue
                if marker:
                    output.extend(base64.b64decode(event['data']))
                    if b'UML_FAIL' in output:
                        raise RuntimeError('Guest command failed')
                    if marker not in output:
                        continue
                    return bytes(output)
                return event
            raise TimeoutError('Guest timed out at '+kind)

        def command(script, seconds=60):
            # Marker split across printf arguments to exclude terminal echo.
            script += ' && printf "UML_%s\\n" PASS || printf "UML_%s\\n" FAIL\r'
            send('write', data=base64.b64encode(script.encode()).decode())
            return wait('output', seconds, b'UML_PASS')

        def check_sandbox():
            # Mirror DSH's probe and workspace-write mounts as the console user.
            # Both directories start writable, so an outside failure tests the fence.
            prefix = 'bwrap --ro-bind / / --dev /dev --unshare-pid --proc /proc --die-with-parent'
            command('test "$(id -u)" != 0 && ' + prefix + ' -- true')
            script = """(
                d=$(mktemp -d "$HOME/.sandbox.XXXXXX") || exit 1;
                trap 'rm -rf "$d"' EXIT;
                mkdir "$d/work" && touch "$d/control" &&
                {prefix} --tmpfs /tmp --bind "$d/work" "$d/work" -- /bin/sh -c
                'echo pass > "$1/work/file" && ! touch "$1/out" 2>/dev/null' probe "$d" &&
                test "$(cat "$d/work/file")" = pass && test ! -e "$d/out"
            )"""
            command(' '.join(script.format(prefix=prefix).split()))

        def check_koffi():
            # Exercise the public loader and native call used by Linux subprocess
            # support. A Web listener alone never loads the optional binding.
            command("""(cd /opt/dsh && node -e 'const k=require("koffi"); if (k.load(null).func("int getpid()")() !== process.pid) process.exit(1)')""")

        def checkpoint_status(name, saving):
            data = command(f'f=/run/checkpoint-{name}; '
                           "until grep -Eq ' (done|failure .*|unsupported layout)$' \"$f\" 2>/dev/null; "
                           'do sleep 1; done; cat "$f"', 360)
            record[name + '_events'] = checkpoint_diagnostics(data)
            return checkpoint_events(data, saving, phase)

        def web(restart=False):
            prefix = 'restart_' if restart else ''
            sent = time.monotonic()
            send('restart_dsh' if restart else 'start_dsh', 'dsh')
            ready = wait('dsh', 430 if beta else 210)
            record[prefix+'node_entries'] = ready.get('aotEntries', -1)
            record[prefix+'aot_tasks'] = ready.get('aotTasks', -1)
            url = ready['url']
            mark(prefix+'service_ms', sent)
            assert url.startswith('http://127.0.0.1:8080/?token=')
            connected = time.monotonic()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor())
            try:
                with opener.open(url, timeout=30) as response:
                    assert response.status == 200 and 'token=' not in response.geturl()
                    assert b'<html' in response.read().lower()
            except Exception:
                raise RuntimeError('DSH loopback handoff failed') from None
            mark(prefix+'http_ms', connected)
            mark(prefix+'total_ms', sent if restart else start)
            return url

        try:
            wait('ready', 120)
            mark('linux_ms', start)
            if checkpoint:
                try:
                    token = web()
                except (RuntimeError, TimeoutError):
                    send('open')
                    wait('opened', 30)
                    data = command('cat /run/checkpoint-status')
                    record['status_events'] = checkpoint_diagnostics(data)
                    raise
                send('open')
                wait('opened', 30)
                if beta:
                    check_koffi()
                    check_sandbox()
                    # This fresh CI disk never contains an account or a model
                    # secret. Only the guest's own local listener is contacted.
                    command('test -f /opt/checkpoint/beta && test ! -e /opt/checkpoint/profile-check.cjs')
                    flag = '/home/dsh/.dsh/.disable-checkpoint'
                    fixture = '/home/dsh/Documents/beta-preserved.txt'
                    if sample == 'prepare':
                        command(f'test ! -e {fixture} && echo preserved >{fixture} && sync')
                    else:
                        command(f'test "$(cat {fixture})" = preserved')
                    if sample == 'resume1':
                        command(f'touch {flag} && sync')
                    if sample == 'resume2':
                        command("grep -Eq '^[0-9]+ cold$' /run/checkpoint-status && "
                                "! grep -Eq '^[0-9]+ restore ' /run/checkpoint-status")
                        command(f'mv {flag} {flag}.finished && sync')
                        record['cold_verified'] = True
                        return token
                    record['status'] = checkpoint_status('status', sample == 'prepare')
                    if sample == 'resume3':
                        # Restart in the same kernel, while the restored
                        # listener and relay still own the profile.
                        if web(restart=True) == token:
                            raise RuntimeError('Manual restart reused the launch token')
                        command(f'test "$(cat {fixture})" = preserved')
                        record['restart_verified'] = True
                    return token
                record['status'] = checkpoint_status('status', sample == 'prepare')
                command('test ! -e /run/checkpoint-next')
                marker = '/home/dsh/.dsh/.checkpoint-timing'
                if phase == 3 and next_phase == 0:
                    command(f'test ! -e {marker} && touch {marker} && sync')
                if phase == 0 and next_phase == 4:
                    command(f'mv {marker} {marker}.finished && sync')
                return token
            token = web()
            send('system_info')
            info = wait('system_info', 15)['info']
            assert 'Alpine' in info['distribution'] and info['architecture'] == 'aarch64'
            send('open')
            wait('opened', 30)
            check_koffi()
            check_sandbox()
            command('test "$(id -u)" != 0')
            # Use a synthetic directory outside the default workspace. A second
            # boot of the same overlay must see the first boot's exact bytes.
            def file_request(op, **fields):
                send(op, 'dsh', **fields)
                reply = wait('file', 30)
                if reply.get('message'):
                    raise RuntimeError('Guest file request failed: ' + op)
                return reply

            home = '/home/dsh'
            fixture = home + '/browse-test'
            assert dict(name='home', kind='folder') in file_request('browse', path='/')['entries']
            data = base64.b64encode(b'workspace-check').decode()
            if sample != 'reopen':
                command('mkdir ~/browse-test')
                file_request('import_at', path=fixture, name='check.txt', size=15)
                assert file_request('write_file', offset=0, data=data)['offset'] == 15
            assert dict(name='browse-test', kind='folder') in file_request('browse', path=home)['entries']
            assert dict(name='check.txt', kind='file') in file_request('browse', path=fixture)['entries']
            assert file_request('export_at', path=fixture, name='check.txt')['size'] == 15
            assert file_request('read_file', offset=0)['data'] == data
            print(sample, 'directory browsing and transfer verified', flush=True)
            # Use shell builtins only between process exit and reading its slot.
            # The fixed-size kernel table is indexed by PID modulo 32.
            for tool in ('git', 'curl', 'wget', 'node'):
                result = command(tool+' --version >/dev/null & p=$!; wait "$p" && { hits=0; '
                                 'while read -r pid gen count; do if [ "$pid" = "$p" ]; then hits=$count; fi; '
                                 'done </proc/harmosail_aot; printf "AOT_%s=%s\\n" '+tool+' "$hits"; }')
                match = re.search(rb'AOT_'+tool.encode()+rb'=(\d+)', result)
                record[tool+'_probe'] = int(match[1]) if match else -1
                print(tool, 'verified' if record[tool+'_probe'] > 0 else 'no AOT evidence', flush=True)
            # Record whether the actual guest Node can locate the prefilled directory.
            probe = command("""NODE_COMPILE_CACHE=/opt/dsh/v8-cache node -e 'const p=require("module").getCompileCacheDir(); console.log("V8_"+"FILES="+(p?require("fs").readdirSync(p).length:0))'""")
            match = re.search(rb'V8_FILES=(\d+)', probe)
            record['cache_files'] = int(match[1]) if match else -1
            if sample == 'first':
                assert web(True) != token
            send('stop_dsh', 'dsh')
            wait('dsh', 15, phase='stopped')
            command('sync')
        finally:
            proc.kill()
            proc.wait()


def main():
    runner, library, image, report = (Path(x).resolve() for x in sys.argv[1:5])
    timings = {}
    if sys.argv[5:] in (['--checkpoint'], ['--checkpoint-profile'], ['--checkpoint-beta']):
        beta = sys.argv[5] == '--checkpoint-beta'
        phases = PROFILE_PHASES if sys.argv[5] == '--checkpoint-profile' else (0,) * (4 if beta else 6)
        with tempfile.TemporaryDirectory(dir=image.parent) as tmp:
            disk = Path(tmp)/'harmosail-vm-dsh-checkpoint.erofs'
            # mkfs.erofs runs as root for the checkpoint image. Do not rely
            # on permission to hardlink its output from an unprivileged job.
            shutil.copyfile(image, disk)
            tokens = set()
            template = None
            for i, phase in enumerate(phases):
                sample = f'resume{i}' if i else 'prepare'
                next_phase = phases[i + 1] if i + 1 < len(phases) else None
                try:
                    current = boot(runner, library, disk, sample, timings, checkpoint=True,
                                   phase=phase, next_phase=next_phase, beta=beta)
                    if not current or current in tokens:
                        raise RuntimeError('Expected a new DSH launch token')
                    tokens.add(current)
                    if beta and sample == 'resume2':
                        if not timings[sample].get('cold_verified'):
                            raise RuntimeError('Cold fallback not verified')
                        continue
                    marker, = [k for k in timings[sample]['status'] if k.startswith('location template-')]
                    if template is not None and template != marker:
                        raise RuntimeError('Checkpoint was replaced')
                    template = marker
                finally:
                    report.write_text(json.dumps(timings))
        return
    if len(sys.argv) == 6:
        # Pair trials on one runner, with a fresh writable disk each time.
        wide = Path(sys.argv[5]).resolve()
        trials = [('wide1', wide), ('stock1', library), ('stock2', library), ('wide2', wide)]
    else:
        trials = [('first', library), ('reopen', library)]
    with tempfile.TemporaryDirectory(dir=image.parent) as tmp:
        for sample, engine in trials:
            folder = Path(tmp)/('first' if sample == 'reopen' else sample)
            disk = folder/'harmosail-vm-dsh-alpine.erofs'
            if sample != 'reopen':
                folder.mkdir()
                os.link(image, disk)
            try:
                boot(runner, engine, disk, sample, timings)
            finally:
                report.write_text(json.dumps(timings))
        for sample, record in timings.items():
            for key in ('node_entries', 'git_probe', 'curl_probe', 'wget_probe', 'node_probe'):
                if record[key] <= 0:
                    raise RuntimeError(f'Missing guest AOT evidence for {sample} {key}')
            if record['cache_files'] < 50:
                raise RuntimeError('Guest cannot access precompiled Web cache')


if __name__ == '__main__':
    main()
