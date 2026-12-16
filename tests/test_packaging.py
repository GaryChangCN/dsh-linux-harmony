# SPDX-License-Identifier: GPL-2.0-only
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build
import receive


class Packaging(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root/'source.hap'
        self.entry = self.root/'entry'
        self.output = self.root/'output.hap'
        scope = patch.multiple(build, ENTRY=self.entry, OUT=self.output, PACKAGES=self.root/'packages')
        scope.start()
        self.addCleanup(scope.stop)
        self.image = bytes(1024) + bytes.fromhex('e2e1f5e0') + bytes(3068)
        self.compressed = subprocess.check_output(['zstd', '-qc'], input=self.image)
        self.license = build.RAW + 'native-licenses/DeepSeek-Harness-LICENSE.txt'
        self.manifest = dict(allocated=len(self.image), size=len(self.image), compressed=len(self.compressed),
                             sha256=hashlib.sha256(self.image).hexdigest())

    def fixture(self):
        with ZipFile(self.source, 'w') as z:
            z.writestr('format', b'dsh-alpine-aot-v1')
            z.writestr(build.MANIFEST, json.dumps(self.manifest))
            z.writestr(build.DISK, self.compressed)
            z.writestr(self.license, 'MIT')
            for name in build.LIBRARIES:
                z.writestr(name, b'\x7fELF\x02' + bytes(13) + b'\xb7\x00')

    def test_separate_packages(self):
        self.fixture()
        meta = {'app': {'bundleName': 'cn.garychang.dshlinux'},
                'module': {'requestPermissions': [{'name': 'ohos.permission.' + n}
                                                  for n in ('INTERNET', 'GET_NETWORK_INFO')]}}
        with build.stage(self.source):
            with ZipFile(self.source) as src, ZipFile(self.output, 'w') as out:
                out.writestr('module.json', json.dumps(meta))
                for name in src.namelist():
                    if name != 'module.json':
                        out.writestr(name, src.read(name))
        full = build.save_package(True)
        with ZipFile(self.output, 'w') as out:
            out.writestr('module.json', json.dumps(meta))
        check = build.save_package(False)
        self.assertNotEqual(full, check)
        self.assertTrue(full.exists())
        self.assertFalse(any(p.is_file() for p in self.entry.rglob('*')))
        for file in (full, check):
            self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(),
                             file.with_suffix('.hap.sha256').read_text().split()[0])

    def test_bad_image_cleans_staged_files(self):
        self.manifest['sha256'] = '0' * 64
        self.fixture()
        with self.assertRaisesRegex(ValueError, 'integrity'):
            with build.stage(self.source):
                self.fail('Damaged image reached the build')
        self.assertFalse(any(p.is_file() for p in self.entry.rglob('*')))

    def test_existing_file_survives(self):
        self.fixture()
        lib = self.entry/build.LIBRARIES[1]
        lib.parent.mkdir(parents=True)
        lib.write_bytes(b'existing')
        with self.assertRaises(FileExistsError):
            with build.stage(self.source):
                self.fail('Overwrote a user file')
        self.assertEqual(lib.read_bytes(), b'existing')
        self.assertFalse((self.entry/build.LIBRARIES[0]).exists())

    def test_reject_wrong_commit_or_expired_artifact(self):
        run = dict(head_sha='other', event='workflow_dispatch', conclusion='success', path=receive.WORKFLOW)
        with patch.object(receive, 'metadata', return_value=run):
            with self.assertRaisesRegex(ValueError, 'pinned'):
                receive.artifact_for(123, 'kernel', 'pinned')
        run['head_sha'] = 'pinned'
        with patch.object(receive, 'metadata', side_effect=[run, {'artifacts': [
                {'name': 'kernel', 'expired': True}]}]):
            with self.assertRaisesRegex(ValueError, 'unexpired'):
                receive.artifact_for(123, 'kernel', 'pinned')

    def test_progress_is_preserved_across_repeated_timeouts(self):
        data = b'12345678'
        path = self.root/'incoming'
        def interrupted(args, stdout, **kwargs):
            start = int(args[3].split('=')[1].split('-')[0])
            stdout.write(data[start:start+1])
            raise receive.subprocess.TimeoutExpired('gh', 150)
        with patch.object(receive.subprocess, 'run', side_effect=interrupted):
            receive.download(dict(id=7, size_in_bytes=8), self.root, path, 1, block=8)
        self.assertEqual(path.read_bytes(), data)

    def test_resume_and_reassemble(self):
        data = bytes(range(30))
        chunks = self.root/'chunks-42'
        chunks.mkdir()
        (chunks/'0').write_bytes(data[:8])
        (chunks/'8').write_bytes(data[8:11])
        ranges = []
        def fake_download(args, stdout, **kwargs):
            span = args[3].split('=')[1]
            start, end = map(int, span.split('-'))
            ranges.append(span)
            stdout.write(data[start:end+1])
        path = self.root/'incoming'
        with patch.object(receive.subprocess, 'run', side_effect=fake_download):
            receive.download(dict(id=42, size_in_bytes=len(data)), self.root, path, 2, block=8)
        self.assertEqual(path.read_bytes(), data)
        self.assertCountEqual(ranges, ['11-15', '16-23', '24-29'])


if __name__ == '__main__':
    unittest.main()
