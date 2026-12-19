# SPDX-License-Identifier: GPL-2.0-only
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
import struct

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
sys.path.insert(0, str(ROOT/'runtime'))
from link import validate
from aot import targets
from aliases import aliases
from audit import check_records, REQUIRED


class Aot(unittest.TestCase):
    def test_checkpoint_native_tools_only_on_experimental_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'opt/dsh').mkdir(parents=True)
            (root/'opt/dsh/commands.list').write_text('')
            files = ['opt/checkpoint/ld-linux-aarch64.so.1', 'opt/checkpoint/libc.so.6',
                     'usr/lib/python3.14/lib-dynload/_socket.cpython-314-aarch64-linux-musl.so']
            elf = b'\x7fELF\x02\x01'+bytes(12)+b'\xb7\x00'
            for name in files:
                (root/name).parent.mkdir(parents=True, exist_ok=True)
                (root/name).write_bytes(elf)
            self.assertEqual(list(targets(root)), [])
            (root/'opt/checkpoint/criu').write_bytes(elf)
            (root/'opt/checkpoint/bridge.py').write_text('#!/usr/bin/python3')
            self.assertCountEqual(targets(root), files + ['opt/checkpoint/criu'])

    def test_embedded_executable_records(self):
        files = sorted(REQUIRED | {'libpython3.14.so'})
        blob = bytearray((len(files)+1)*4096)
        blob[:6] = b'\x7fELF\x02\x01'
        struct.pack_into('<H', blob, 18, 183)
        struct.pack_into('<Q', blob, 32, 64)
        struct.pack_into('<HH', blob, 54, 56, 1)
        struct.pack_into('<IIQQQQ', blob, 64, 1, 5, 4096, 0, 0, len(files)*4096)
        inputs = {}
        for i, name in enumerate(files, 1):
            pos = i*4096
            blob[pos:pos+8] = b'UMLAOT16'
            struct.pack_into('<5I', blob, pos+8, 3, 256, 1, 256, 512)
            path = '/usr/bin/'+name
            inputs[path] = '01'*32
            struct.pack_into('<96s32s', blob, pos+256, path.encode(), bytes.fromhex(inputs[path]))
            struct.pack_into('<II', blob, pos+256+192, 10, 2)
        self.assertEqual(set(check_records(blob, '00'*32, inputs)), set(inputs))
        with self.assertRaisesRegex(ValueError, 'digest mismatch'):
            check_records(blob, '02'*32, inputs)
        struct.pack_into('<I', blob, 68, 7)
        with self.assertRaisesRegex(ValueError, 'Writable'):
            check_records(blob, '00'*32, inputs)

    def test_reject_other_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack = Path(tmp)
            image = pack/'alpine.erofs'
            image.write_bytes(b'original')
            sha = hashlib.sha256(image.read_bytes()).hexdigest()
            (pack/'release.json').write_text(json.dumps(dict(system_sha256=sha, inputs={
                '/usr/bin/node':'a','/bin/busybox':'b','/usr/bin/git':'c','/usr/bin/curl':'d','/usr/bin/wget':'e'})))
            self.assertEqual(validate(image, pack), sha)
            image.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'different image'):
                validate(image, pack)

    def test_long_native_addon_keeps_one_short_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root/'opt/dsh/node_modules'/('long-module-'*8)/'native.node'
            p.parent.mkdir(parents=True)
            p.write_bytes(b'\x7fELF\x02\x01'+bytes(12)+b'\xb7\x00')
            (root/'opt/dsh/commands.list').write_text('')
            # Some dependency tarballs contain prebuilds for unrelated targets.
            (p.parent/'frame-forwarding.node').write_bytes(b'MZ'+bytes(20))
            aliases(root)
            aliases(root)
            name, = targets(root)
            self.assertLessEqual(len('/'+name), 95)
            self.assertTrue((root/name).samefile(p))

    def test_hard_links_and_scripts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'opt/dsh').mkdir(parents=True)
            (root/'bin').mkdir()
            (root/'bin/git').write_bytes(b'\x7fELF\x02\x01'+bytes(12)+b'\xb7\x00')
            (root/'bin/git-clone').hardlink_to(root/'bin/git')
            (root/'bin/npm').write_text('#!/usr/bin/node')
            (root/'opt/dsh/commands.list').write_text('/bin/git\n/bin/git-clone\n/bin/npm\n')
            self.assertEqual(list(targets(root)), ['bin/git'])
