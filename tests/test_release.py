# SPDX-License-Identifier: GPL-2.0-only
import sys
import hashlib
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from release import LIBRARIES, MANIFEST, check_module, check_runtime, expected_digest


class ReleaseTests(unittest.TestCase):
    def test_only_native_libraries_are_stripped(self):
        def strip(args, check):
            self.assertTrue(check)
            self.assertEqual(args[0].name, 'llvm-strip')
            self.assertEqual(args[1], '--strip-all')
            self.assertEqual(args[2].read_bytes(), b'library+symbols')
            args[2].write_bytes(b'library')

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            with ZipFile(directory/'source.zip', 'w') as archive:
                archive.writestr(MANIFEST, b'original')
                archive.writestr(LIBRARIES[0], b'library+symbols')
            with ZipFile(directory/'source.zip') as source, patch.dict(
                    'os.environ', DEVECO_SDK_HOME=tmp), patch('release.subprocess.run', side_effect=strip) as run:
                self.assertEqual(expected_digest(source, MANIFEST, directory), hashlib.sha256(b'original').hexdigest())
                run.assert_not_called()
                self.assertEqual(expected_digest(source, LIBRARIES[0], directory), hashlib.sha256(b'library').hexdigest())
                run.assert_called_once()

    def test_excludes_experiments(self):
        prefix = '/opt/dsh/node_modules/@koromix/koffi-linux-arm64/'
        musl = {prefix + 'musl_arm64/koffi.node': 'digest'}
        with self.assertRaisesRegex(ValueError, 'Bubblewrap'):
            check_runtime({'aot': musl})
        musl['/usr/bin/bwrap'] = 'digest'
        check_runtime({'checkpointTest': False, 'checkpointWeb': False, 'aot': musl})
        for bindings in ({}, {**musl, prefix + 'linux_arm64/koffi.node': 'digest'}):
            with self.assertRaisesRegex(ValueError, 'Koffi'):
                check_runtime({'aot': bindings})
        for key in ('checkpointTest', 'checkpointWeb', 'checkpointBeta', 'checkpointRevision'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_runtime({key: True, 'aot': musl})

    def test_release_identity(self):
        version = dict(bundleName='cn.garychang.dshlinux', versionCode=20001, versionName='0.2.1')
        module = dict(name='entry', mainElement='EntryAbility', requestPermissions=[
            dict(name='ohos.permission.' + p) for p in ('GET_NETWORK_INFO', 'INTERNET')])
        meta = dict(app=dict(version, debug=False), module=module)
        check_module(meta, version)
        for key, value in [('debug', True), ('bundleName', 'test'), ('versionCode', 1), ('versionName', '0')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_module(dict(meta, app=dict(meta['app'], **{key: value})), version)
        with self.assertRaises(ValueError):
            check_module(dict(meta, module=dict(module, requestPermissions=[])), version)
