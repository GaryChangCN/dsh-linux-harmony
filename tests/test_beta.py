# SPDX-License-Identifier: GPL-2.0-only
"""Network Beta controller tests use only temporary, synthetic homes."""
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent/'checkpoint'/(name+'.py'))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class Beta(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.boot = module('boot')
        self.bridge = module('bridge')
        self.boot.result = self.root/'status'
        self.boot.route = self.root/'web'
        self.boot.route.mkdir()
        self.boot.gate = self.root/'gate'
        self.boot.beta = True
        self.boot.profile_check = False
        self.bridge.status = str(self.boot.result)
        self.home = self.root/'home'
        self.home.mkdir()
        self.image = self.root/'template'
        self.image.mkdir()

    def test_corrupt_snapshot_requests_cold_without_altering_data(self):
        for name in ('.credentials.yaml', 'settings', 'chat', 'workspace'):
            (self.home/name).write_bytes(b'preserve')
        (self.image/'saved').write_bytes(b'{"binding":')
        with patch.object(self.boot, 'run', lambda: self.boot.restore(self.image, self.home)), \
                patch.object(self.boot, 'invoke') as invoke:
            self.boot.main()
            invoke.assert_not_called()
        self.assertTrue(self.bridge.can_start_cold(self.bridge.state()))
        self.assertFalse(self.bridge.verified(self.bridge.state()))
        self.assertEqual((self.image/'saved').read_bytes(), b'{"binding":')
        self.assertTrue(all(f.read_bytes() == b'preserve' for f in self.home.iterdir()))
        self.assertFalse(self.boot.gate.exists())

    def test_fallback_needs_exclusive_profile_and_explicit_beta(self):
        with patch.object(self.boot, 'run', return_value=False), \
                patch.object(self.boot, 'stop_restored', return_value=False):
            self.boot.main()
        self.assertFalse(self.bridge.can_start_cold(self.bridge.state()))
        (self.boot.route/'profile-error').mkdir()
        self.assertFalse(self.boot.allow_cold())
        with patch.object(self.boot, 'profile_check', True):
            self.assertFalse(self.boot.allow_cold())
        with patch.object(self.boot, 'beta', False):
            self.assertFalse(self.boot.allow_cold())

    def test_no_release_on_unknown_pid(self):
        (self.boot.route/'after').write_text('fixture')
        self.assertFalse(self.boot.allow_cold())
        with patch.object(os, 'kill') as kill:
            (self.root/'checkpoint-pid').write_text('1')
            self.assertFalse(self.boot.allow_cold())
            kill.assert_not_called()

    def test_expired_attempt_cannot_bypass_cold_gate(self):
        for records in ([], ['cold'], ['cold', 'done', 'failure'], ['proof 1', 'done'],
                        ['restore 0', 'http 401', 'done']):
            self.assertFalse(self.bridge.can_start_cold(records))
        self.assertFalse(self.bridge.verified(['web', 'restore 0', 'proof 1', 'http 401', 'cold', 'done']))

    def test_cold_cli_only_forwards_verified_local_address(self):
        address = 'http://127.0.0.1:8080/?token=' + 'b'*43
        command = [sys.executable, '-c', "print('private'); print('dsh web: " + address +
                   "', flush=True); import time; time.sleep(.3)"]
        for codes, expected in (([404, 401], (address+'\n').encode()), ([200], b'')):
            with patch.dict(os.environ, HOME=str(self.home)):
                output = io.BytesIO()
                self.bridge.cold_start(command, Mock(side_effect=codes), output)
                self.assertEqual(output.getvalue(), expected)

    @unittest.skipUnless(os.getenv('DSH_TEST_BIN'), 'real DSH binary required')
    def test_real_cold_launch_after_rejection(self):
        # Run the exact relay in an unprivileged child on the test loopback.
        import select
        import urllib.request
        source = Path(__file__).parent/'checkpoint'
        env = dict(PATH=os.environ['PATH'], HOME=str(self.home), NO_COLOR='1', DSH_TELEMETRY_DISABLED='1')
        script = """
import sys
sys.path.insert(0, sys.argv[1])
import bridge, boot
raise SystemExit(bridge.cold_start(sys.argv[2:], lambda t: boot.probe(t, '127.0.0.1'), sys.stdout.buffer))
"""
        args = [sys.executable, '-c', script, str(source.resolve()), str(Path(os.environ['DSH_TEST_BIN']).resolve()),
                'web', '--no-open', '--host', '127.0.0.1', '--port', '8080', '--public-url',
                'http://127.0.0.1:8080', '--trusted-host', '127.0.0.1:8080']
        seen = set()
        for _ in range(2):
            with subprocess.Popen(args, cwd=self.home, env=env, start_new_session=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
                try:
                    self.assertTrue(select.select([proc.stdout], [], [], 30)[0])
                    url = proc.stdout.readline().decode().strip()
                    self.assertTrue(url.startswith('http://127.0.0.1:8080/?token=') and url not in seen)
                    seen.add(url)
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                         urllib.request.HTTPCookieProcessor())
                    try:
                        with opener.open(url, timeout=5) as response:
                            self.assertEqual(response.status, 200)
                            self.assertTrue(b'<html' in response.read().lower())
                    except Exception:
                        self.fail('authenticated local page unavailable')
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, 15)
                    proc.wait(timeout=10)
