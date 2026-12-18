# SPDX-License-Identifier: GPL-2.0-only
import hashlib
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
signing = importlib.import_module('sign-debug')


class DebugSigning(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.hap = root/'debug.hap'
        self.cert = root/'dev.cer'
        self.cert.write_text('test-cert')
        with ZipFile(self.hap, 'w') as archive:
            archive.writestr('module.json', json.dumps({'app': {
                'bundleName': signing.BUNDLE, 'debug': True,
                'minAPIVersion': 60101024, 'targetAPIVersion': 260000026}}))
            for name in [signing.DISK, *signing.LIBRARIES]:
                archive.writestr(name, b'data')
        self.hap.with_suffix('.hap.sha256').write_text(hashlib.sha256(self.hap.read_bytes()).hexdigest())
        self.profile = {'type': 'debug', 'validity': {'not-before': 50, 'not-after': 100},
                        'bundle-info': {'bundle-name': signing.BUNDLE, 'development-certificate': 'test-cert'},
                        'debug-info': {'device-ids': ['test-phone']}}

    def verify(self, target='usb', level=b'24 \n'):
        replies = [json.dumps(self.profile)]
        if target is not None:
            replies.extend([b'udid: test-phone', level])
        with patch.object(signing, 'checked', side_effect=replies), \
                patch.object(signing.time, 'time', return_value=75):
            return signing.verify_inputs(self.hap, self.hap.parent/'debug.p7b', self.cert, target)

    def test_offline_single_device_only(self):
        self.assertEqual(self.verify(None), 24)
        self.profile['debug-info']['device-ids'].append('second-phone')
        with self.assertRaisesRegex(ValueError, 'single-device'):
            self.verify(None)

    def test_supported_api(self):
        self.assertEqual(self.verify(), 24)
        self.assertEqual(self.verify(level=b'26'), 24)
        with self.assertRaisesRegex(ValueError, 'requires API 24'):
            self.verify(level=b'23')
        with self.assertRaisesRegex(ValueError, 'Cannot read'):
            self.verify(level=b'')

    def test_reject_invalid_profile(self):
        for obj, field, value in [
            (self.profile, 'type', 'release'),
            (self.profile['bundle-info'], 'bundle-name', 'cn.garychang.harmonsail'),
            (self.profile['validity'], 'not-after', 75),
            (self.profile['validity'], 'not-before', 80),
            (self.profile['bundle-info'], 'development-certificate', 'wrong-cert'),
            (self.profile['debug-info'], 'device-ids', ['other-phone'])
        ]:
            with self.subTest(field=field), patch.dict(obj, {field: value}), self.assertRaises(ValueError):
                self.verify()

    def test_reject_changed_package(self):
        with self.hap.open('ab') as f:
            f.write(b'tampered')
        with self.assertRaisesRegex(ValueError, 'digest'):
            self.verify()
