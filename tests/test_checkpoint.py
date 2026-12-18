# SPDX-License-Identifier: GPL-2.0-only
"""Test the experiment's handoff rules without privileged tools or real images."""
import importlib.util
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch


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
