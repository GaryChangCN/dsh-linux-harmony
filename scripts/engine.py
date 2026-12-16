#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build a second mixed engine with a larger per-vCPU page identification cache."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HS = Path(__file__).resolve().parents[1]/'third_party/HarmoSail'


def wide_link(args, env):
    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp)
        shutil.copytree(HS/'scripts', copy/'scripts')
        (copy/'.work').symlink_to(HS/'.work', target_is_directory=True)
        for folder in ('aot', 'port'):
            relative = Path('kernel/uml/full')/folder
            shutil.copytree(HS/relative, copy/relative)
        source = copy/'kernel/uml/full/aot/page_entry.cpp'
        text = source.read_text()
        match = 'constexpr unsigned verdict_slots = 512, verdict_capacity = verdict_slots;'
        if text.count(match) != 1:
            raise ValueError('Recheck the upstream page cache before changing its capacity')
        # Only memoize the existing hash result for a live immutable frame stamp.
        # All disk, permission, lifetime and instruction checks are unchanged.
        source.write_text(text.replace(match, match.replace('512', '16384')))
        subprocess.run([sys.executable, copy/'scripts/link-uml-target.py', *args], env=env, check=True)


if __name__ == '__main__':
    wide_link(sys.argv[1:], os.environ)
