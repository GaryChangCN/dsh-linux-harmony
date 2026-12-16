# SPDX-License-Identifier: GPL-2.0-only
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
sys.path.insert(0, str(ROOT/'runtime'))
from link import validate
from aot import targets
from aliases import aliases


class Aot(unittest.TestCase):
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
