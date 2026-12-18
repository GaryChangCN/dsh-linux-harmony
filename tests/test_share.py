# SPDX-License-Identifier: GPL-2.0-only
import json
from pathlib import Path
import runpy
import tempfile
import unittest

share = runpy.run_path(str(Path(__file__).resolve().parents[1]/'dsh/share-zod.py'))['share']


class SharedLeaf(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        packages = {}
        self.paths = []
        for name, version in [('', '2'), ('a', '1'), ('b', '1'), ('c', '2')]:
            prefix = f'node_modules/@deepseek-ai/{name}/' if name else ''
            rel = prefix+'node_modules/zod'
            path = self.root/rel
            path.mkdir(parents=True)
            (path/'package.json').write_text(json.dumps(dict(name='zod', version=version)))
            (path/'LICENSE').write_text('fixture')
            packages[rel] = dict(version=version, integrity='sha512-test'+version)
            self.paths.append(path)
        (self.root/'package-lock.json').write_text(json.dumps(dict(packages=packages)))

    def test_same_version_and_contents(self):
        self.assertEqual(share(self.root), 1)
        root, a, b, c = self.paths
        self.assertTrue(a.samefile(b))
        self.assertFalse(root.samefile(c))
        self.assertFalse(a.samefile(c))
        self.assertEqual((b/'LICENSE').read_text(), 'fixture')
        self.assertFalse(b.readlink().is_absolute())

    def test_abort_on_changed_contents(self):
        (self.paths[1]/'LICENSE').write_text('changed')
        with self.assertRaises(ValueError):
            share(self.root)
        self.assertFalse(any(p.is_symlink() for p in self.paths))
