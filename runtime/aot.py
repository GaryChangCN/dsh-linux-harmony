# SPDX-License-Identifier: GPL-2.0-only
"""Select Alpine's real AArch64 ELF files, including split libnode/libpython builds."""
from pathlib import Path
import sys

def targets(root):
    seen = set()
    for pattern in ('usr/bin/node', 'usr/lib/libnode.so*', 'bin/busybox', 'lib/ld-musl-aarch64.so.1',
                    'lib/libc.musl-aarch64.so.1', 'bin/bash', 'usr/bin/bash', 'usr/bin/python3.*',
                    'usr/lib/libpython3*.so*', 'usr/lib/libstdc++.so*', 'usr/lib/libcrypto.so*',
                    'usr/lib/libssl.so*', 'usr/lib/libuv.so*', 'usr/lib/libz.so*', 'usr/bin/git',
                    'usr/bin/rg', 'opt/dsh/node_modules/**/*.node'):
        for path in sorted(root.glob(pattern)):
            if path.is_symlink() or not path.is_file():
                continue
            with path.open('rb') as f:
                head = f.read(20)
            if head[:6] == b'\x7fELF\x02\x01' and head[18:] == b'\xb7\x00' and path not in seen:
                seen.add(path)
                yield str(path.relative_to(root))

if __name__ == '__main__':
    names = list(targets(Path(sys.argv[1])))
    if not {'usr/bin/node','bin/busybox'} <= set(names) or not any('python3' in n for n in names):
        raise SystemExit('Missing required Alpine ELF files')
    print(*names, sep='\n')
