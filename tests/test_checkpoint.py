# SPDX-License-Identifier: GPL-2.0-only
"""Test the experiment's handoff rules without privileged tools or real images."""
import http.client
import json
import importlib.util
import os
from pathlib import Path
from contextlib import nullcontext
import runpy
import select
import socket
import shutil
import subprocess as sp
import sys
import tempfile
import time
import unittest
import urllib.request
from unittest.mock import Mock, patch


class Checkpoint(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('checkpoint', Path(__file__).parent/'checkpoint/boot.py')
        self.boot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.boot)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.home = root/'checkpoint-home'
        self.boot.base = root/'images'
        self.boot.result = root/'report'
        self.boot.gate = root/'release'
        self.boot.route = root/'route'
        self.image = self.boot.base/'web'
        self.image.mkdir(parents=True)
        self.boot.route.mkdir()
        self.boot.binding = lambda: 'fixture-kernel'
        (self.image/'proof').write_bytes(b'a'*64)
        (self.image/'inventory.img').write_bytes(b'fixture')
        self.saved = self.image/'saved'
        self.saved.write_text(json.dumps(dict(binding=self.boot.binding(),
                                        files=self.boot.inventory(self.image), template='ab'*8)))

    def test_experimental_controller_imports_overlap_network_setup(self):
        tests = Path(__file__).parent
        build = runpy.run_path(str(tests/'checkpoint/early_init.py'))['build']
        script = build(tests.parent/'rootfs/init')
        sp.run(['/bin/sh', '-n'], input=script, check=True)
        steps = [b'tmpfs /run', b'python3 -I -S -B /opt/checkpoint/boot.py',
                 b'ifconfig eth0', b': >/run/checkpoint-setup', b'exec /bin/busybox init']
        self.assertEqual(sorted(steps, key=script.index), steps)
        copy = self.boot.base/'init'
        copy.write_bytes(script)
        with self.assertRaises(ValueError):
            build(copy)

    def test_setup_timeout_cannot_start_restore_or_touch_network(self):
        with patch.dict(os.environ, DSH_INIT_TIMES='0.20 0.30'), \
                patch.object(self.boot, 'wait_for', return_value=False) as wait, \
                patch.object(self.boot, 'run_tool') as tool, patch.object(self.boot, 'web_experiment') as web:
            self.boot.run()
            wait.assert_called_once_with(self.boot.result.parent/'checkpoint-setup', timeout=10)
            tool.assert_not_called()
            web.assert_not_called()
            self.assertIn('failure SetupTimeout 0', self.boot.result.read_text())

    def test_setup_measurements_do_not_include_raw_input(self):
        (self.boot.result.parent/'checkpoint-setup').touch()
        with patch.object(self.boot, 'entered', 1.0):
            for clocks in ('0.20 0.30', '0.40 0.10', 'private'):
                with patch.dict(os.environ, DSH_INIT_TIMES=clocks):
                    self.assertTrue(self.boot.setup_ready())
        rows = self.boot.result.read_text().splitlines()
        self.assertEqual([r.partition(' ')[2] for r in rows], ['procms 200', 'launchms 300'])

    def test_web_requires_complete_verified_restore(self):
        spec = importlib.util.spec_from_file_location('bridge', Path(__file__).parent/'checkpoint/bridge.py')
        bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge)
        records = ['web', 'restore 0', 'proof 1', 'http 401', 'done']
        self.assertTrue(bridge.verified(records))
        for index in range(len(records)):
            self.assertFalse(bridge.verified(records[:index] + records[index+1:]))
        self.assertFalse(bridge.verified(['web', 'restore 0', 'proof 1', 'http 200', 'done']))

        with patch.object(bridge, 'state', side_effect=[records[:3]] * 110 + [records]), \
                patch.object(bridge, 'time') as clock:
            clock.monotonic.return_value = 4
            self.assertTrue(bridge.wait_verified(160))
            clock.monotonic.return_value = 160
            self.assertFalse(bridge.wait_verified(160))

    def test_delayed_http_still_requires_401(self):
        for status in (401, 200):
            with self.subTest(status=status), patch.object(self.boot, 'time') as clock, \
                    patch.object(self.boot, 'probe') as probe:
                clock.monotonic.side_effect = (self.boot.started + i / 10 for i in range(120))
                probe.side_effect = [ConnectionRefusedError()] * 110 + [status]
                self.assertEqual(self.boot.wait_for_web(), status == 401)
                self.assertEqual(probe.call_count, 111)
                self.assertIn(f'http {status}', self.boot.result.read_text())

    def test_route_registration_can_follow_listen(self):
        for final in (401, 200):
            with self.subTest(final=final), patch.object(self.boot, 'time') as clock, \
                    patch.object(self.boot, 'probe') as probe:
                clock.monotonic.return_value = self.boot.started + 1
                probe.side_effect = [404, final]
                self.assertEqual(self.boot.wait_for_web(), final == 401)
                self.assertEqual(probe.call_count, 2)
                self.assertTrue(self.boot.result.read_text().endswith(f'http {final}\n'))

    def test_missing_route_expires_without_handoff(self):
        with patch.object(self.boot, 'time') as clock, \
                patch.object(self.boot, 'probe') as probe:
            clock.monotonic.side_effect = (self.boot.started + t for t in (0, 1, 90, 90, 90))
            probe.return_value = 404
            self.assertFalse(self.boot.wait_for_web())
            self.assertIn('http 404', self.boot.result.read_text())
            self.assertNotIn('http 401', self.boot.result.read_text())

    def test_http_timeout_stays_inside_relay_deadline(self):
        (self.boot.route/'returned').mkdir(parents=True)
        (self.boot.route/'private').mkdir()
        with patch.object(self.boot, 'time') as clock, \
                patch.object(self.boot, 'probe') as probe:
            clock.monotonic.return_value = self.boot.started + 144
            def advance(_):
                clock.monotonic.return_value = self.boot.started + 145
            clock.sleep.side_effect = advance
            probe.side_effect = ConnectionRefusedError(111, 'private')
            self.assertFalse(self.boot.wait_for_web())
            probe.assert_called_once_with(1)
            self.assertEqual(self.boot.result.read_text(),
                             '145000 failure HttpTimeout 111\n145000 location returned\n')

    def test_repeated_restore_does_not_modify_or_consume_image(self):
        original = {f.name: f.read_bytes() for f in self.image.iterdir()}

        def restore(image, action, *args):
            self.assertEqual((image, action), (self.image, 'restore'))
            (self.boot.route/'after').write_bytes(b'a'*64)
            (self.boot.route/'profile').write_text('0')
            return True

        with patch.object(Path, 'is_socket', return_value=True), \
                patch.object(self.boot, 'run_tool', return_value=(13, 0)) as mount, \
                patch.object(self.boot, 'invoke', side_effect=restore) as tool, \
                patch.object(self.boot, 'wait_for_web', return_value=True):
            for _ in range(12):
                self.assertTrue(self.boot.restore(self.image, self.home))
                self.assertFalse(self.boot.gate.exists())
                self.assertFalse(self.boot.restore(self.image, self.home))
                (self.boot.route/'after').unlink()  # fresh tmpfs
            self.assertEqual(tool.call_count, 12)
            self.assertEqual(mount.call_count, 12)
            mount.assert_called_with(['/bin/busybox', 'mount', '-o', 'bind', '/home/dsh', self.home], 10)
        self.assertEqual(original, {f.name: f.read_bytes() for f in self.image.iterdir()})

    def test_profile_timings_only_report_known_relative_markers(self):
        route = self.boot.route
        def restore(*args):
            (route/'after').write_bytes(b'a'*64)
            (route/'profile').write_text('0')
            os.utime(route/'after', (100, 100))
            for name, stamp in [('configured', 101), ('reloaded', 103), ('private', 101), ('theme', 99)]:
                (route/name).mkdir()
                os.utime(route/name, (stamp, stamp))
            return True

        with patch.object(Path, 'is_socket', return_value=True), \
                patch.object(self.boot, 'run_tool', return_value=(13, 0)), \
                patch.object(self.boot, 'invoke', side_effect=restore), \
                patch.object(self.boot, 'wait_for_web', return_value=True):
            self.assertTrue(self.boot.restore(self.image, self.home))
        events = [row.partition(' ')[2] for row in self.boot.result.read_text().splitlines()]
        self.assertEqual(events[3:], ['location configured-1000', 'location reloaded-3000',
                                      'location profile-0', 'proof 1'])

    def test_prefetch_only_advises_largest_validated_pages_and_is_optional(self):
        pages = self.image/'pages-1.img'
        with pages.open('wb') as out:
            out.truncate(32 * 1024 * 1024)
        (self.image/'pages-2.img').write_bytes(b'small')
        (self.image/'pages-3.img').symlink_to(pages)
        files = self.boot.inventory(self.image)
        with patch.object(os, 'posix_fadvise', create=True, side_effect=OSError()) as advise, \
                patch.object(os, 'POSIX_FADV_WILLNEED', 3, create=True):
            self.assertFalse(self.boot.restore(self.image, self.home))
            advise.assert_not_called()
            self.boot.prefetch_pages(self.image, files)
            advise.assert_called_once()
            fd, offset, count, mode = advise.call_args.args
            self.assertEqual((offset, count, mode), (0, 16 * 1024 * 1024, 3))
            with self.assertRaises(OSError):
                os.fstat(fd)

    def test_failed_restore_leaves_image_and_gate_closed(self):
        with patch.object(Path, 'is_socket', return_value=True), \
                patch.object(self.boot, 'invoke', return_value=False):
            self.assertFalse(self.boot.restore(self.image, self.home))
        self.assertTrue(self.saved.is_file())
        self.assertFalse(self.boot.gate.exists())

    def test_missing_broker_preserves_template(self):
        (self.boot.route/'broker').touch()
        with patch.object(self.boot, 'invoke') as tool, patch.object(self.boot.time, 'sleep'):
            self.assertFalse(self.boot.restore(self.image, self.home))
            tool.assert_not_called()
        self.assertTrue(self.saved.exists())

    def test_empty_profile_never_reaches_http_probe(self):
        def restore(*args):
            (self.boot.route/'after').write_bytes(b'a'*64)
            (self.boot.route/'profile').touch()
            return True

        with patch.object(Path, 'is_socket', return_value=True), \
                patch.object(self.boot, 'run_tool', return_value=(13, 0)), \
                patch.object(self.boot, 'invoke', side_effect=restore), \
                patch.object(self.boot, 'wait_for_web') as probe:
            self.assertFalse(self.boot.restore(self.image, self.home))
            probe.assert_not_called()
        self.assertIn('failure ProfileFormat 0', self.boot.result.read_text())

    def test_broker_timeout_after_restore_does_not_mount_or_release(self):
        with patch.object(self.boot, 'invoke', return_value=True) as tool, \
                patch.object(self.boot, 'run_tool') as mount, patch.object(self.boot.time, 'sleep'):
            self.assertFalse(self.boot.restore(self.image, self.home))
            tool.assert_called_once()
            mount.assert_not_called()
            self.assertFalse(self.boot.gate.exists())
            self.assertTrue(self.saved.exists())

    def test_invalid_template_fails_closed(self):
        with patch.object(self.boot, 'invoke') as tool:
            with patch.object(self.boot, 'binding', return_value='changed'):
                self.assertFalse(self.boot.restore(self.image, self.home))
            (self.image/'inventory.img').write_bytes(b'')
            self.assertFalse(self.boot.restore(self.image, self.home))
            self.saved.unlink()
            self.assertFalse(self.boot.restore(self.image, self.home))
            tool.assert_not_called()

    def test_mount_failure_never_releases_server(self):
        with patch.object(Path, 'is_socket', return_value=True), \
                patch.object(self.boot, 'invoke', return_value=True), \
                patch.object(self.boot, 'run_tool', return_value=(13, 1)), \
                patch.object(self.boot, 'wait_for_web') as check:
            self.assertFalse(self.boot.restore(self.image, self.home))
            self.assertFalse(self.boot.gate.exists())
            check.assert_not_called()

    def test_wrong_proof_does_not_reach_http(self):
        def mismatch(*args):
            (self.boot.route/'after').write_bytes(b'b'*64)
            return True
        with patch.object(Path, 'is_socket', return_value=True), \
                patch.object(self.boot, 'run_tool', return_value=(13, 0)), \
                patch.object(self.boot, 'invoke', side_effect=mismatch), \
                patch.object(self.boot, 'wait_for_web') as check:
            self.assertFalse(self.boot.restore(self.image, self.home))
            check.assert_not_called()

    def test_only_prepare_once(self):
        self.image.rename(self.boot.base/'unpublished')
        with patch.object(self.boot, 'prepare', return_value=True) as prepare, \
                patch.object(self.boot, 'restore') as restore, \
                patch.object(self.boot.pwd, 'getpwnam', return_value=Mock(pw_uid=os.getuid(), pw_gid=os.getgid())), \
                patch.object(self.boot.os, 'chown'):
            self.boot.web_experiment()
            (self.boot.base/'unpublished').rename(self.image)
            for i in range(8):
                self.boot.result = self.boot.base.parent/str(i)/'report'
                self.boot.route = self.boot.result.parent
                self.boot.route.mkdir()
                self.boot.web_experiment()
            prepare.assert_called_once()
            self.assertEqual(restore.call_count, 9)
            self.assertFalse((self.boot.base/'web-next').exists())

    def test_only_complete_dumps_are_published(self):
        self.image.rename(self.boot.base/'previous')
        (self.boot.route/'before').write_bytes(b'a'*64)
        def dump(staging, action, *args):
            self.assertEqual(action, 'dump')
            self.assertFalse(self.image.exists())
            (staging/'inventory.img').write_bytes(b'fixture')
            (staging/'pages-1.img').write_bytes(b'pages')
            return True
        child = Mock(pid=os.getpid())
        with patch.object(self.boot, 'instance', return_value=nullcontext(child)), \
                patch.object(self.boot, 'reserve_pids'), patch.object(self.boot.os, 'sync'), \
                patch.object(Path, 'iterdir', return_value=[1, 2]), \
                patch.object(self.boot, 'invoke', return_value=False) as invoke:
            self.assertFalse(self.boot.prepare([], None, self.image))
            self.assertFalse(self.image.exists())
            invoke.side_effect = dump
            self.assertTrue(self.boot.prepare([], None, self.image))
        self.assertTrue(self.saved.is_file())
        self.assertEqual(self.boot.inventory(self.image), json.loads(self.saved.read_text())['files'])

    def test_criu_counts_only_its_own_native_entries(self):
        with patch.object(self.boot, 'run_tool', return_value=(13, 0)), \
                patch.object(Path, 'read_text', return_value='header\n13 1 87\n37 1 119\n'):
            self.assertTrue(self.boot.invoke(self.image, 'restore'))
        self.assertIn('aot 87', self.boot.result.read_text())
        self.assertRegex(self.boot.result.read_text(), r'childcpu [0-9]+')

    def test_guest_command_redirects_and_reaps(self):
        log = self.boot.route/'redirect'
        with log.open('wb') as f:
            pid, code = self.boot.run_tool(['/bin/sh', '-c', 'echo test >&2; exit 3'], 5, log=f)
        self.assertEqual(code, 3)
        self.assertEqual(log.read_bytes(), b'test\n')
        with self.assertRaises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)
        with self.assertRaises(TimeoutError):
            self.boot.run_tool(['/bin/sleep', '60'], .05)

    def test_local_probe_requires_complete_valid_headers(self):
        cases = [
            ([b'HTTP/1.1 4', b'01 Unauthorized\r\nX-Example: value\r\n\r', b'\nbody'], 401),
            ([b'HTTP/1.0 404 Not Found\r\n\r\n'], 404),
            ([b'HTTP/1.1 200 OK\r\n\r\nHTTP/1.1 401 Unauthorized'], 200),
            ([b'HTTP/1.1 401 Bad\r\n', b''], ConnectionError),
            ([b'HTTP/1.1 4010 Bad\r\n\r\n'], ValueError),
            ([b'HTTP/1.1 401 OK\r\ninvalid field\r\n\r\n'], ValueError),
            ([b'a' * 4096] * 4, TimeoutError),
        ]
        for blocks, expected in cases:
            with self.subTest(expected=expected), patch.object(socket, 'socket') as factory:
                conn = factory.return_value.__enter__.return_value
                conn.recv.side_effect = blocks
                if isinstance(expected, int):
                    self.assertEqual(self.boot.probe(3), expected)
                else:
                    with self.assertRaises(expected):
                        self.boot.probe(3)
                conn.connect.assert_called_once_with(('10.0.2.15', 8080))
                req, = conn.sendall.call_args.args
                self.assertEqual(req, b'GET / HTTP/1.1\r\nHost: 127.0.0.1:8080\r\nConnection: close\r\n\r\n')
                factory.return_value.__exit__.assert_called_once()

    def test_report_excludes_raw_errors(self):
        with patch.object(self.boot, 'run_tool') as command:
            def failure(args, timeout, **kwargs):
                log = args[args.index('-o') + 1]
                self.assertNotEqual(log.parent, self.image)
                log.write_text('Error (test.c:42): Permission denied: private fixture')
                return 13, 1
            command.side_effect = failure
            self.assertFalse(self.boot.invoke(self.image, 'dump'))
            self.assertEqual(command.call_args.kwargs['env']['CRIU_FAULT'], '135')
        text = self.boot.result.read_text()
        self.assertNotIn('private fixture', text)
        self.assertIn('test.c:42', text)
        self.assertIn('Permission denied', text)


@unittest.skipUnless(os.getenv('DSH_TEST_BIN'), 'set DSH_TEST_BIN to run official dsh')
class WebRelay(unittest.TestCase):
    def test_persistent_profile_after_blank_template(self):
        # Exercise the ordinary path without the offline fixture between
        # seeding, modifying and verifying the persisted records.
        self.run_profile([1, 0, 2, 0, 3, 4])

    def test_stock_cold_start_between_profile_restores(self):
        # The second restore verifies the grant, settings, two messages,
        # projection cache and workspace, then edits them and signs out.
        self.run_profile([1, 2, 3], cold_after_seed=True)

    def test_offline_login_retry_callback_and_reopen(self):
        self.run_profile([0, 0], sign_in=True)

    def test_invalid_credentials_block_handoff_without_rewriting(self):
        self.run_profile([0], blocked=('.credentials.yaml', b'records: ['))

    def test_profile_marker_is_invisible_until_written(self):
        self.run_profile([1, 0], pause_write=True)

    def test_malformed_schedule_cannot_be_replaced_by_an_empty_scheduler(self):
        self.run_profile([0], blocked=('storages/schedule.json', b'{"unit":'))

    def test_malformed_workspace_blocks_reopen_without_replacing_data(self):
        self.run_profile([0], blocked=('storages/workspace.json', b'{"unit":'))

    def test_explicitly_disabled_storage_stays_disabled(self):
        self.run_profile([0], blocked=('cordis.patch.yml', b'- id: storage-domain\n  disabled: true\n'))

    def run_profile(self, stages, blocked=None, pause_write=False, cold_after_seed=False, sign_in=False):
        fixture = Path(__file__).parent/'checkpoint'
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root = Path(tmp)
            home, profile = root/'home', root/'persistent'
            profile.mkdir()
            route = root/'checkpoint-web'
            code = (fixture/'barrier.cjs').read_text().replace('/run/', tmp + '/')
            code = code.replace('/home/dsh/Documents', str(root/'persistent-documents'))
            if pause_write:
                # Stop exactly between creation and write, even on a fast host.
                code += """
const write = fs.writeFileSync
fs.writeFileSync = function (name, data, options) {
  if (name !== route + 'profile.tmp' && name !== route + 'profile') {
    return write.apply(this, arguments)
  }
  const fd = fs.openSync(name, options.flag)
  try {
    mark('opened')
    const sleep = new Int32Array(new SharedArrayBuffer(4))
    while (!fs.existsSync(route + 'continue')) Atomics.wait(sleep, 0, 0, 10)
    write(fd, data)
  } finally { fs.closeSync(fd) }
}
"""
            if sign_in:
                shutil.copyfile(fixture.parent/'offline-account.cjs', root/'offline-account.cjs')
                anchor = "mark('connected')"
                self.assertEqual(code.count(anchor), 1)
                code = code.replace(anchor, anchor + """
      require('./offline-account.cjs')(context.get('deepseekAccount'), process.env.REOPEN === '1')
        .then(() => mark('login-ok'), () => process.exit(1))
""")
            (root/'barrier.cjs').write_text(code)
            documents = root/'persistent-documents'
            overlay = root/'workspace.yml'
            overlay.write_text('- id: workspace-controller\n  config:\n    documentsDirectory: ' + str(documents) + '\n')
            if blocked:
                name, content = blocked
                document = profile/'.dsh'/name
                document.parent.mkdir(parents=True)
                document.write_bytes(content)
                document.chmod(0o600)
            env = dict(PATH=os.environ['PATH'], HOME=str(home), DSH_HOME=str(home/'.dsh'),
                       NO_COLOR='1', DSH_TELEMETRY_DISABLED='1', NODE_OPTIONS='--require='+str(root/'barrier.cjs'))
            command = [Path(os.environ['DSH_TEST_BIN']).resolve(), 'web', '--patch', str(overlay),
                       '--no-open', '--host', '127.0.0.1', '--port', '8080',
                       '--public-url', 'http://127.0.0.1:8080', '--trusted-host', '127.0.0.1:8080']
            # No account requests from the synthetic profile, including
            # during the unmodified CLI cold launch between two restores.
            offline = root/'offline.cjs'
            offline.write_text("""
globalThis.fetch = async () => { throw Error('offline fixture') }
const net = require('node:net')
const connect = net.Socket.prototype.connect
net.Socket.prototype.connect = function (...args) {
  const options = Array.isArray(args[0]) ? args[0][0] : args[0]
  if (!options?.path && options?.host !== '127.0.0.1') throw Error('offline fixture')
  return Reflect.apply(connect, this, args)
}
""")
            preload = '--require=' + str(offline)
            env['NODE_OPTIONS'] = preload + ' ' + env['NODE_OPTIONS']

            def records():
                return {p: p.read_bytes() for base in (home, documents) for p in base.rglob('*')
                        if p.is_file() and not p.is_symlink()}

            for n, stage in enumerate(stages):
                if sign_in:
                    env['REOPEN'] = str(n)
                check = root/'profile-check.cjs'
                timing = profile/'.dsh/.checkpoint-timing'
                if stage or n == 3:
                    shutil.copyfile(fixture/check.name, check)
                else:
                    check.unlink(missing_ok=True)
                if n == 3:
                    timing.touch()
                elif timing.exists():
                    timing.unlink()
                if stage == 3:
                    schedule = profile/'.dsh/storages/schedule.json'
                    self.assertFalse(schedule.exists())
                    record = dict(id='offline', kind='at', title='Example', prompt='Example',
                                  scheduledAt='2099-01-01T00:00:00.000Z')
                    task = dict(record=record, status='paused')
                    saved = json.dumps(dict(unit=dict(name='schedule', version=2),
                                            tables=dict(tasks=dict(offline=task)))).encode()
                    schedule.write_bytes(saved)
                if stage in (3, 4):
                    # Inspect the live domain after either a selective or a full reload.
                    with check.open('a') as js:
                        js.write('''
const verify = module.exports
module.exports = async (ctx, docs) => {
  const tasks = ctx.get('storageDomain').get('schedule').table('tasks')
  assert.equal(tasks.get('offline').status, 'paused')
  return verify(ctx, docs)
}
''')
                if stage == 4:
                    # A global overlay must force full recomposition.
                    (profile/'.dsh/cordis.patch.yml').write_text('[]\n')
                route.mkdir()
                home.mkdir()
                proc = sp.Popen(command, env=env, cwd=home, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
                def wait_for(name):
                    end = time.monotonic() + 30
                    while not (route/name).exists():
                        if proc.poll() is not None or time.monotonic() >= end:
                            self.fail(f'profile check failed at {n} / {name}')
                        time.sleep(.02)
                relay = socket.socket(socket.AF_UNIX)
                try:
                    relay.bind(str(route/'broker'))
                    relay.listen(1)
                    wait_for('before')
                    self.assertTrue((route/'warmed').is_dir())
                    self.assertFalse((route/'listening').exists())
                    self.assertFalse((home/'.dsh/.credentials.yaml').exists())
                    # Simulate the guest bind mount only after the clean barrier.
                    home.rename(root/f'blank-{n}')
                    profile.rename(home)
                    if not stage:
                        before = records()
                    (root/'checkpoint-release').touch()
                    if blocked:
                        self.assertNotEqual(proc.wait(timeout=15), 0)
                        self.assertTrue((route/'after').exists())
                        self.assertFalse((route/'profile').exists())
                        self.assertFalse((route/'listening').exists())
                        self.assertTrue((home/'.dsh'/name).read_bytes() == content)
                        return
                    if pause_write:
                        wait_for('opened')
                        self.assertFalse((route/'profile').exists())
                        (route/'continue').touch()
                    wait_for('profile')
                    self.assertEqual((route/'profile').read_text(), str(stage))
                    self.assertTrue((route/'configured').is_dir() and (route/'reloaded').is_dir())
                    self.assertEqual((route/'reopened').is_dir(), stage not in (3, 4))
                    self.assertEqual((route/'theme').is_dir(), n > 0 and stage != 4 and not sign_in)
                    if not stage:
                        wait_for('connected')
                        probe = runpy.run_path(str(fixture/'boot.py'))['probe']
                        self.assertEqual(probe(3, '127.0.0.1'), 401)
                        if sign_in:
                            wait_for('login-ok')
                        if not sign_in or n > 0:
                            self.assertTrue(before and before == records(), 'persisted data changed on reopen')
                finally:
                    relay.close()
                    proc.kill()
                    proc.wait()
                (root/'checkpoint-release').unlink()
                if cold_after_seed and stage == 1:
                    probe = runpy.run_path(str(fixture/'boot.py'))['probe']
                    with sp.Popen(command, env=dict(env, NODE_OPTIONS=preload), cwd=home,
                                  stdout=sp.DEVNULL, stderr=sp.DEVNULL) as cold:
                        try:
                            end = time.monotonic() + 30
                            while time.monotonic() < end and cold.poll() is None:
                                try:
                                    if probe(3, '127.0.0.1') == 401:
                                        break
                                except OSError:
                                    pass
                                time.sleep(.05)
                            else:
                                self.fail('cold service never became ready')
                        finally:
                            cold.kill()
                home.rename(profile)
                if stage in (3, 4):
                    self.assertTrue(schedule.read_bytes() == saved)
                route.rename(root/f'old-{n}')

    def test_real_web_waits_for_verification(self):
        # Exercise the real listener and relay locally. Only the boot and
        # restore events are simulated. No CRIU or guest privileges required.
        fixture = Path(__file__).parent/'checkpoint'
        temp = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(temp.cleanup)
        tmp = temp.name
        root = Path(tmp)
        route = root/'checkpoint-web'
        route.mkdir()
        for name in ('barrier.cjs', 'bridge.py'):
            (root/name).write_text((fixture/name).read_text().replace('/run/', tmp + '/'))
        # Detect native watches even if a dependency catches a watch error.
        (root/'trace.cjs').write_text("""
const fs = require('node:fs')
const watch = fs.watch
fs.watch = function (...args) {
  fs.writeFileSync('native-watch', '')
  return Reflect.apply(watch, this, args)
}
require('node:module').syncBuiltinESMExports()
""")
        status = root/'checkpoint-status'
        env = dict(PATH=os.environ['PATH'], NO_COLOR='1',
                   NODE_OPTIONS=f'--require={root}/trace.cjs --require={root}/barrier.cjs')
        command = [Path(os.environ['DSH_TEST_BIN']).resolve(), 'web', '--no-open', '--host',
                   '127.0.0.1', '--port', '8080', '--public-url', 'http://127.0.0.1:8080',
                   '--trusted-host', '127.0.0.1:8080']
        def start_relay():
            status.write_text('0 web\n1 restore 0\n')
            proc = sp.Popen([sys.executable, '-ISB', 'bridge.py'], cwd=root, stdout=sp.PIPE)
            self.addCleanup(proc.stdout.close)
            self.addCleanup(proc.wait, timeout=5)
            self.addCleanup(proc.kill)
            return proc

        def start_web(home):
            args = dict(env, HOME=str(home), DSH_HOME=str(home/'.dsh'))
            proc = sp.Popen(command, env=args, cwd=home, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            self.addCleanup(proc.wait, timeout=5)
            self.addCleanup(proc.kill)
            return proc

        def wait_for(path, child):
            end = time.monotonic() + 30
            while not path.exists():
                if child.poll() is not None or relay.poll() is not None or time.monotonic() >= end:
                    self.fail('missing Web checkpoint stage ' + path.name)
                time.sleep(.05)

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor())

        def release(home, child, old_url=None):
            (root/'checkpoint-release').touch()
            wait_for(route/'connected', child)
            self.assertTrue(all((route/name).is_dir() for name in ('returned', 'listening')))
            self.assertTrue((route/'before').read_bytes() == (route/'after').read_bytes())
            with status.open('a') as log:
                log.write('2 proof 1\n')
                log.flush()
                self.assertFalse(select.select([relay.stdout], [], [], .2)[0])
                client = http.client.HTTPConnection('127.0.0.1', 8080, timeout=3)
                try:
                    client.request('GET', '/')
                    self.assertEqual(client.getresponse().status, 401)
                finally:
                    client.close()
                log.write('3 http 401\n4 done\n')
            self.assertTrue(select.select([relay.stdout], [], [], 6)[0])
            url = relay.stdout.readline().decode().strip()
            self.assertTrue(url.startswith('http://127.0.0.1:8080/?token='))
            if old_url:
                self.assertFalse(url == old_url)
                with self.assertRaises(urllib.error.HTTPError) as rejected:
                    opener.open('http://127.0.0.1:8080/', timeout=5)
                self.assertEqual(rejected.exception.code, 401)
                rejected.exception.close()
                # Don't include either launch address in assertion output.
                stale = http.client.HTTPConnection('127.0.0.1', 8080, timeout=3)
                try:
                    stale.request('GET', '/?' + old_url.partition('?')[2])
                    self.assertEqual(stale.getresponse().status, 401)
                finally:
                    stale.close()
            try:
                with opener.open(url, timeout=5) as page:
                    valid = page.status == 200 and 'token=' not in page.geturl() and b'<html' in page.read().lower()
            except Exception:
                self.fail('local Web handoff failed')
            self.assertTrue(valid)
            return url

        previous = None
        for i in range(3):
            if i:
                route.rename(root/f'old-route-{i}')
                route.mkdir()
                (root/'checkpoint-release').unlink()
            relay = start_relay()
            child = start_web(root)
            wait_for(route/'broker', child)
            wait_for(route/'before', child)
            self.assertFalse((root/'native-watch').exists())
            self.assertFalse((route/'after').exists())
            with socket.socket() as check:
                check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                check.bind(('127.0.0.1', 8080))
                check.listen(1)
            self.assertFalse((route/'connected').exists())
            previous = release(root, child, previous)
            relay.terminate()
            self.assertEqual(child.wait(timeout=8), 0)
            relay.wait(timeout=5)


class Roundtrip(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('roundtrip', Path(__file__).parent/'checkpoint/roundtrip.py')
        self.lab = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.lab)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root/'boot').write_bytes(b'first')
        self.complete = self.root/'complete'
        self.complete.touch()

    def test_requires_new_kernel_and_single_use(self):
        with patch.object(self.lab.os, 'sync') as sync:
            with self.assertRaises(RuntimeError):
                self.lab.claim(self.root, b'first')
            self.assertTrue(self.complete.exists())
            self.lab.claim(self.root, b'second')
            self.assertFalse(self.complete.exists())
            with self.assertRaises(RuntimeError):
                self.lab.claim(self.root, b'third')
            sync.assert_called_once()

    def test_reject_previous_proof(self):
        (self.root/'after').write_bytes(b'old')
        with self.assertRaises(RuntimeError):
            self.lab.claim(self.root, b'second')
        self.assertTrue(self.complete.exists())

    def test_keep_worker_ids_free(self):
        with patch.object(self.lab.sp, 'Popen') as launch:
            child = launch.return_value.__enter__.return_value
            child.wait.return_value = 0
            pids = iter([4, 5, 6])
            def spawn(command):
                self.assertEqual(command, ['/bin/true'])
                child.pid = next(pids)
                return launch.return_value
            launch.side_effect = spawn
            self.lab.reserve_ids(6)
            self.assertEqual(launch.call_count, 3)
            for invalid in (1, 10000):
                with self.assertRaises(RuntimeError):
                    self.lab.reserve_ids(invalid)
            self.assertEqual(launch.call_count, 3)

    def test_incomplete_image(self):
        self.complete.unlink()
        with self.assertRaises(FileNotFoundError):
            self.lab.claim(self.root, b'second')
        self.assertFalse((self.root/'used').exists())


@unittest.skipUnless(shutil.which('cc'), 'requires a native C compiler')
class InterruptedWaits(unittest.TestCase):
    def test_signal_wait_control(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(__file__).parent/'checkpoint/wait.c'
            binary = Path(temp)/'wait-test'
            sp.run(['cc', '-Wall', '-Werror', '-pthread', '-O2', source, '-o', binary], check=True)
            sp.run([binary], check=True, timeout=10)


class GuestCheckpointReport(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('smoke', Path(__file__).with_name('guest-smoke.py'))
        smoke = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(smoke)
        self.smoke = smoke

    def test_private_copy_is_shared_only_between_test_boots(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root/'alpine.erofs'
            image.write_bytes(b'fixture')
            image.chmod(0o444)
            checked = []
            def run(runner, library, disk, sample, timings, checkpoint, **kwargs):
                self.assertTrue(checkpoint)
                self.assertFalse(disk.samefile(image))
                self.assertEqual(disk.read_bytes(), b'fixture')
                checked.append(disk)
                timings[sample] = {'status': {'location template-0123456789abcdef': 5}}
                return sample
            args = ['smoke', 'runner', 'library', str(image), str(root/'report'), '--checkpoint']
            with patch.object(self.smoke.sys, 'argv', args), patch.object(self.smoke, 'boot', run):
                self.smoke.main()
            self.assertEqual(checked, [checked[0]] * 6)
            self.assertFalse(checked[0].exists())
            self.assertEqual(image.read_bytes(), b'fixture')

    def test_profile_checks_surround_five_regular_reopens(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root/'alpine.erofs'
            image.write_bytes(b'fixture')
            phases = []
            def run(runner, library, disk, sample, timings, checkpoint, phase, next_phase, beta):
                self.assertTrue(checkpoint)
                self.assertFalse(beta)
                phases.append((phase, next_phase))
                timings[sample] = {'status': {'location template-0123456789abcdef': 5}}
                return sample
            args = ['smoke', 'runner', 'library', str(image), str(root/'report'), '--checkpoint-profile']
            with patch.object(self.smoke.sys, 'argv', args), patch.object(self.smoke, 'boot', run):
                self.smoke.main()
            expected = [1, 2, 3, 0, 0, 0, 0, 0, 4]
            self.assertEqual(phases, list(zip(expected, expected[1:] + [None])))

    def test_beta_requires_cold_and_reuses_template_afterwards(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root/'alpine.erofs'
            image.write_bytes(b'fixture')
            def run(runner, library, disk, sample, timings, checkpoint, phase, next_phase, beta):
                self.assertTrue(checkpoint and beta)
                self.assertEqual(phase, 0)
                timings[sample] = ({'cold_verified': cold} if sample == 'resume2' else
                                   {'status': {'location template-0123456789abcdef': 5}})
                return sample
            args = ['smoke', 'runner', 'library', str(image), str(root/'report'), '--checkpoint-beta']
            with patch.object(self.smoke.sys, 'argv', args), patch.object(self.smoke, 'boot', run):
                cold = False
                with self.assertRaisesRegex(RuntimeError, 'Cold fallback'):
                    self.smoke.main()
                cold = True
                self.smoke.main()
                self.assertIn('resume3', (root/'report').read_text())

    def check_rejected_sequence(self, rotate):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root/'alpine.erofs'
            image.write_bytes(b'fixture')
            def run(runner, library, disk, sample, timings, checkpoint, **kwargs):
                marker = 'a' if sample == 'prepare' or not rotate else 'b'
                timings[sample] = {'status': {'location template-' + marker * 16: 5}}
                return sample if rotate else 'duplicate'
            args = ['smoke', 'runner', 'library', str(image), str(root/'report'), '--checkpoint']
            with patch.object(self.smoke.sys, 'argv', args), patch.object(self.smoke, 'boot', run):
                self.smoke.main()

    def test_reject_repeated_token(self):
        with self.assertRaisesRegex(RuntimeError, 'launch token'):
            self.check_rejected_sequence(False)

    def test_reject_rebuilt_template(self):
        with self.assertRaisesRegex(RuntimeError, 'replaced'):
            self.check_rejected_sequence(True)

    def test_diagnostics_report_failure_without_raw_pty_data(self):
        data = (b'private prompt\r\n2 location initialized\r\n3 threads 11\n4 dump 1\n'
                b'5 location criu/mem.c:88\n6 failure OSError 1\n7 exit -1\n'
                b'8 unrelated input\n9 location secret\n9 aot 72\n9 imports 250\n10 done\n')
        self.assertEqual(self.smoke.checkpoint_diagnostics(data),
                         ['2 location initialized', '3 threads 11', '4 dump 1',
                          '5 location criu/mem.c:88', '6 failure OSError 1', '7 exit -1', '9 aot 72', '9 imports 250', '10 done'])

    def test_only_complete_sanitized_sequences(self):
        smoke = self.smoke
        saved = b'1 location initialized\r\n2 threads 11\r\n2 prepared\n3 dump 0\n4 saved\n'
        restored = (b'5 location template-0123456789abcdef\n6 restore 0\r\n6 location home\n'
                    b'7 location memory\n7 location profile-0\n7 proof 1\n8 http 401\r\n9 done\n')
        self.assertEqual(smoke.checkpoint_events(saved + restored, True)['saved'], 4)
        self.assertEqual(smoke.checkpoint_events(b'private\n' + restored, False)['done'], 9)
        final = restored.replace(b'profile-0', b'profile-4')
        self.assertEqual(smoke.checkpoint_events(final, False, 4)['done'], 9)
        with self.assertRaises(RuntimeError):
            smoke.checkpoint_events(restored, False, 4)
        for invalid in (restored.replace(b'401', b'404'), restored.replace(b'proof 1', b'proof 0'),
                        restored.replace(b'profile-0', b'profile-1'), restored.replace(b'location home', b''),
                        restored.replace(b'location memory', b''), restored.replace(b'8 http', b'5 http'),
                        saved, saved + restored,
                        restored + restored, restored.split(b'\n', 1)[1]):
            with self.assertRaises(RuntimeError):
                smoke.checkpoint_events(invalid, False)
