#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Coalesce identical leaf packages in a fresh, disposable npm ci installation."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import sys


def fingerprint(path):
    files = {}
    for base, dirs, names in os.walk(path):
        for name in dirs + names:
            item = Path(base)/name
            if item.is_symlink() or name == 'node_modules':
                raise ValueError('Expected a self-contained Zod package')
            if name in names:
                if not item.is_file():
                    raise ValueError('Unexpected package file')
                files[item.relative_to(path)] = hashlib.sha256(item.read_bytes()).digest()
    return files


def share(root):
    root = root.resolve()
    lock = json.loads((root/'package-lock.json').read_bytes())['packages']
    groups = {}
    for path in sorted((root/'node_modules/@deepseek-ai').glob('*/node_modules/zod')):
        if path.resolve() != path:
            raise ValueError('Unexpected symlink in npm install')
        entry = lock[path.relative_to(root).as_posix()]
        meta = json.loads((path/'package.json').read_bytes())
        if (meta['name'] != 'zod' or meta['version'] != entry['version']
                or not entry['integrity'].startswith('sha512-')
                or any(meta.get(key) for key in ('dependencies', 'peerDependencies', 'optionalDependencies'))):
            raise ValueError('Recheck the Zod lock and package layout')
        groups.setdefault((entry['version'], entry['integrity']), []).append(path)
    count = 0
    for paths in groups.values():
        if len(paths) < 2:
            continue
        reference = fingerprint(paths[0])
        if any(fingerprint(p) != reference for p in paths[1:]):
            raise ValueError('Zod copies differ after installation')
        # Node keys ESM and CommonJS by real path. Keep the first package at its
        # locked location and retain every other import path and license lookup.
        for path in paths[1:]:
            shutil.rmtree(path)
            path.symlink_to(os.path.relpath(paths[0], path.parent), target_is_directory=True)
            count += 1
    return count


if __name__ == '__main__':
    print('Shared duplicate Zod packages:', share(Path(sys.argv[1])))
