# SPDX-License-Identifier: GPL-2.0-only
"""Test the experiment's handoff rules without privileged tools or real images."""
import http.client
import importlib.util
import os
from pathlib import Path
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
        self.boot.base = root/'images'
        self.boot.result = root/'report'
        self.boot.gate = root/'release'
        self.boot.route = root/'route'
        self.image = self.boot.base/'small'
        self.image.mkdir(parents=True)
        self.home = root/'fixture-small'
        self.home.mkdir()
        self.boot.Path = lambda name: root if name == '/var/lib' else Path(name)
        self.saved = self.image/'saved'
        self.saved.touch()
        (self.image/'proof').write_bytes(b'a'*64)
        (self.image/'boot').write_bytes(b'previous')
        self.boot.boot_digest = lambda: b'current'

    def test_same_guest_boot(self):
        (self.image/'boot').write_bytes(b'current')
        with patch.object(self.boot, 'invoke') as tool:
            self.assertFalse(self.boot.probe('small', []))
            tool.assert_not_called()
        self.assertTrue(self.saved.exists())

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
                    patch.object(self.boot.http.client, 'HTTPConnection') as connect:
                clock.monotonic.side_effect = (self.boot.started + i / 10 for i in range(120))
                client = connect.return_value
                client.request.side_effect = [ConnectionRefusedError()] * 110 + [None]
                client.getresponse.return_value.status = status
                self.assertEqual(self.boot.wait_for_web(), status == 401)
                self.assertEqual(client.close.call_count, 111)
                self.assertIn(f'http {status}', self.boot.result.read_text())

    def test_route_registration_can_follow_listen(self):
        for final in (401, 200):
            with self.subTest(final=final), patch.object(self.boot, 'time') as clock, \
                    patch.object(self.boot.http.client, 'HTTPConnection') as connect:
                clock.monotonic.return_value = self.boot.started + 1
                client = connect.return_value
                client.getresponse.side_effect = [Mock(status=code) for code in (404, final)]
                self.assertEqual(self.boot.wait_for_web(), final == 401)
                self.assertEqual(client.close.call_count, 2)
                self.assertTrue(self.boot.result.read_text().endswith(f'http {final}\n'))

    def test_missing_route_expires_without_handoff(self):
        with patch.object(self.boot, 'time') as clock, \
                patch.object(self.boot.http.client, 'HTTPConnection') as connect:
            clock.monotonic.side_effect = (self.boot.started + t for t in (0, 1, 90, 90, 90))
            connect.return_value.getresponse.return_value.status = 404
            self.assertFalse(self.boot.wait_for_web())
            self.assertIn('http 404', self.boot.result.read_text())
            self.assertNotIn('http 401', self.boot.result.read_text())

    def test_http_timeout_stays_inside_relay_deadline(self):
        (self.boot.route/'returned').mkdir(parents=True)
        (self.boot.route/'private').mkdir()
        with patch.object(self.boot, 'time') as clock, \
                patch.object(self.boot.http.client, 'HTTPConnection') as connect:
            clock.monotonic.return_value = self.boot.started + 144
            def advance(_):
                clock.monotonic.return_value = self.boot.started + 145
            clock.sleep.side_effect = advance
            connect.return_value.request.side_effect = ConnectionRefusedError(111, 'private')
            self.assertFalse(self.boot.wait_for_web())
            self.assertEqual(connect.call_args.kwargs['timeout'], 1)
            self.assertEqual(self.boot.result.read_text(),
                             '145000 failure HttpTimeout 111\n145000 location returned\n')

    def restore(self, tool_ok, expected, proof=None):
        def invoke(directory, action, *args):
            self.assertEqual(action, 'restore')
            self.assertEqual(directory, self.image)
            self.assertFalse(self.saved.exists())
            self.assertTrue((self.image/'consumed').exists())
            if proof is not None:
                (self.home/'after').write_bytes(proof)
            return tool_ok
        with patch.object(self.boot, 'invoke', side_effect=invoke) as tool, patch.object(self.boot.os, 'sync'):
            self.assertEqual(self.boot.probe('small', []), expected)
            self.assertFalse(self.boot.probe('small', []))
            tool.assert_called_once()
        self.assertFalse(self.boot.gate.exists())

    def test_missing_broker_preserves_unreleased_web_image(self):
        self.boot.route.mkdir()
        (self.boot.route/'broker').touch()
        self.image.rename(self.boot.base/'web')
        with patch.object(self.boot, 'invoke') as tool, patch.object(self.boot.time, 'sleep'):
            self.assertFalse(self.boot.probe('web', []))
            tool.assert_not_called()
        self.assertTrue((self.boot.base/'web/saved').exists())
        self.assertFalse(self.boot.gate.exists())

    def test_consume_once(self):
        self.restore(True, True, b'a'*64)

    def test_wrong_proof(self):
        self.restore(True, False, b'b'*64)

    def test_reject_stale_proof(self):
        (self.home/'after').write_bytes(b'a'*64)
        with patch.object(self.boot, 'invoke') as tool:
            self.assertFalse(self.boot.probe('small', []))
            tool.assert_not_called()

    def test_failed_restore(self):
        self.restore(False, False)

    def test_partial_save(self):
        self.saved.unlink()
        with patch.object(self.boot, 'invoke') as tool:
            self.assertFalse(self.boot.probe('small', []))
            tool.assert_not_called()

    def test_only_verified_first_reopen_prepares_an_independent_standby(self):
        first = self.boot.base/'web'
        first.mkdir()
        (first/'saved').touch()
        initial_report = self.boot.result
        with patch.object(self.boot, 'instance') as instance, \
                patch.object(self.boot, 'probe', return_value=False) as run, \
                patch.object(self.boot.os, 'sync'), patch.object(self.boot, 'reserve_pids') as reserve, \
                patch.object(self.boot.time, 'sleep') as sleep:
            self.boot.web_experiment()
            self.assertEqual(run.call_count, 1)
            instance.return_value.__exit__.assert_called_once()
            sleep.assert_not_called()
            reserve.reset_mock()
            run.reset_mock()
            run.return_value = True
            self.boot.web_experiment()
            self.assertEqual([call.kwargs['standby'] for call in run.call_args_list], [False, True])
            self.assertIs(run.call_args.kwargs['parked'], instance.return_value.__enter__.return_value)
            self.assertEqual(self.boot.result.name, 'checkpoint-next')
            self.assertNotIn('begin', initial_report.read_text())
            reserve.assert_called_once_with(6000)

    def test_missing_standby_never_replays_consumed_fixture(self):
        first = self.boot.base/'web'
        first.mkdir()
        (first/'consumed').touch()
        with patch.object(self.boot, 'probe') as run, patch.object(self.boot.os, 'sync'):
            self.boot.web_experiment()
            run.assert_not_called()
            (self.boot.base/'web-next').mkdir()
            self.boot.web_experiment()
            run.assert_called_once()
            self.assertTrue(run.call_args.kwargs['standby'])

    def test_report_excludes_raw_errors(self):
        with patch.object(self.boot.sp, 'run') as command:
            command.return_value.returncode = 1
            (self.image/'dump.log').write_text('Error (test.c:42): Permission denied: private fixture')
            self.assertFalse(self.boot.invoke(self.image, 'dump'))
            self.assertEqual(command.call_args.kwargs['env']['CRIU_FAULT'], '135')
        text = self.boot.result.read_text()
        self.assertNotIn('private fixture', text)
        self.assertIn('test.c:42', text)
        self.assertIn('Permission denied', text)


@unittest.skipUnless(os.getenv('DSH_TEST_BIN'), 'set DSH_TEST_BIN to run official dsh')
class WebRelay(unittest.TestCase):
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

        def start_web(home, parked=False):
            args = dict(env, HOME=str(home), DSH_HOME=str(home/'.dsh'))
            if parked:
                args['DSH_CHECKPOINT_PARK'] = '1'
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
            self.assertTrue((home/'before').read_bytes() == (home/'after').read_bytes())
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

        relay = start_relay()
        other = root/'standby'
        other.mkdir()
        standby = start_web(other, parked=True)
        child = start_web(root)
        wait_for(route/'broker', child)
        wait_for(root/'before', child)
        self.assertFalse((root/'native-watch').exists())
        self.assertFalse((root/'after').exists())
        # Initialization has completed, but neither a client nor the broker
        # should be able to reach this instance before the restore gate.
        with socket.socket() as check:
            check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            check.bind(('127.0.0.1', 8080))
            check.listen(1)
        self.assertFalse((route/'connected').exists())
        url = release(root, child)
        # A clean second initialization must reach the same closed-listener
        # barrier without taking the first service's port or touching its HOME.
        self.assertFalse((other/'.dsh').exists())
        self.assertFalse((other/'before').exists())
        (root/'checkpoint-release').unlink()
        (root/'checkpoint-warmup').touch()
        wait_for(other/'before', standby)
        self.assertFalse((other/'native-watch').exists())
        self.assertIsNone(standby.poll())
        self.assertFalse((other/'after').exists())
        self.assertNotEqual((root/'before').read_bytes(), (other/'before').read_bytes())
        with opener.open('http://127.0.0.1:8080/', timeout=5) as page:
            self.assertEqual(page.status, 200)
        relay.terminate()
        self.assertEqual(child.wait(timeout=8), 0)

        relay.wait(timeout=5)
        route.rename(root/'old-route')
        route.mkdir()
        relay = start_relay()
        wait_for(route/'broker', standby)
        release(other, standby, url)
        relay.terminate()
        self.assertEqual(standby.wait(timeout=8), 0)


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
            def run(runner, library, disk, sample, timings, checkpoint):
                self.assertTrue(checkpoint)
                self.assertFalse(disk.samefile(image))
                self.assertEqual(disk.read_bytes(), b'fixture')
                checked.append(disk)
                return sample
            args = ['smoke', 'runner', 'library', str(image), str(root/'report'), '--checkpoint']
            with patch.object(self.smoke.sys, 'argv', args), patch.object(self.smoke, 'boot', run):
                self.smoke.main()
            self.assertEqual(checked, [checked[0]] * 3)
            self.assertFalse(checked[0].exists())
            self.assertEqual(image.read_bytes(), b'fixture')

    def test_diagnostics_report_failure_without_raw_pty_data(self):
        data = (b'private prompt\r\n2 location initialized\r\n3 threads 11\n4 dump 1\n'
                b'5 location criu/mem.c:88\n6 failure OSError 1\n7 exit -1\n'
                b'8 unrelated input\n9 location secret\n10 done\n')
        self.assertEqual(self.smoke.checkpoint_diagnostics(data),
                         ['2 location initialized', '3 threads 11', '4 dump 1',
                          '5 location criu/mem.c:88', '6 failure OSError 1', '7 exit -1', '10 done'])

    def test_only_complete_sanitized_sequences(self):
        smoke = self.smoke
        saved = b'1 location initialized\r\n2 threads 11\r\n2 prepared\n3 dump 0\n4 saved\n5 done\n'
        restored = b'1 restore 0\r\n2 proof 1\r\n3 http 401\r\n4 done\r\n'
        self.assertEqual(smoke.checkpoint_events(saved, True)['saved'], 4)
        self.assertEqual(smoke.checkpoint_events(b'private\n' + restored, False),
                         {'restore 0': 1, 'proof 1': 2, 'http 401': 3, 'done': 4})
        for invalid in (restored.replace(b'401', b'404'), restored.replace(b'proof 1', b'proof 0'),
                        restored.replace(b'3 http', b'9 http'), saved):
            with self.assertRaises(RuntimeError):
                smoke.checkpoint_events(invalid, False)
