# SPDX-License-Identifier: GPL-2.0-only
"""Test the experiment's handoff rules without privileged tools or real images."""
import importlib.util
from pathlib import Path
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

    def restore(self, tool_ok, expected):
        def invoke(directory, action, *args):
            self.assertEqual(action, 'restore')
            self.assertEqual(directory, self.image)
            self.assertFalse(self.saved.exists())
            self.assertTrue((self.image/'consumed').exists())
            return tool_ok
        with patch.object(self.boot, 'invoke', side_effect=invoke) as tool, patch.object(self.boot.os, 'sync'):
            self.assertEqual(self.boot.probe('small', []), expected)
            self.assertFalse(self.boot.probe('small', []))
            tool.assert_called_once()
        self.assertFalse(self.boot.gate.exists())

    def test_consume_once(self):
        (self.home/'after').write_bytes(b'a'*64)
        self.restore(True, True)

    def test_wrong_proof(self):
        (self.home/'after').write_bytes(b'b'*64)
        self.restore(True, False)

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
