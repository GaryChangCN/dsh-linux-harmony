# SPDX-License-Identifier: GPL-2.0-only
"""Create short ELF aliases before hashing the final Alpine base."""
from pathlib import Path
import hashlib
import sys


def aliases(root):
    dest = root/'opt/dsh/aot'
    dest.mkdir(exist_ok=True)
    for path in sorted((root/'opt/dsh/node_modules').rglob('*.node')):
        if path.is_symlink() or not path.is_file():
            continue
        name = str(path.relative_to(root)).encode()
        if len(name) > 94:
            short = dest/(hashlib.sha256(name).hexdigest()[:32]+'.node')
            if not short.exists():
                short.hardlink_to(path)
            if not short.samefile(path):
                raise ValueError('Invalid AOT alias')


if __name__ == '__main__':
    aliases(Path(sys.argv[1]))
