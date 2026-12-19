# SPDX-License-Identifier: GPL-2.0-only
"""Select Alpine's real AArch64 ELF files, including split libnode/libpython builds."""
from pathlib import Path
import sys

def targets(root):
    seen = set()
    tools = (root/'opt/dsh/commands.list').read_text().splitlines()
    patterns = [path.lstrip('/') for path in tools]
    patterns.extend(('usr/bin/node', 'usr/lib/libnode.so*', 'bin/busybox', 'lib/ld-musl-aarch64.so.1',
                    'lib/libc.musl-aarch64.so.1', 'bin/bash', 'usr/bin/bash', 'usr/bin/python3.*',
                    'usr/lib/libpython3*.so*', 'usr/lib/libstdc++.so*', 'usr/lib/libcrypto.so*',
                    'usr/lib/libssl.so*', 'usr/lib/libuv.so*', 'usr/lib/libz.so*', 'usr/bin/git',
                    'usr/bin/rg', 'usr/lib/libcurl.so*', 'usr/lib/libnghttp*.so*', 'usr/lib/libpcre*.so*',
                    'usr/lib/libssh*.so*','usr/lib/libjq.so*','usr/lib/libonig.so*',
                    'usr/lib/libzstd.so*','usr/lib/liblzma.so*','lib/libz.so*','usr/lib/libbrotli*.so*',
                    'usr/lib/libexpat.so*','usr/lib/libcares.so*','usr/lib/libsqlite3.so*',
                    'opt/dsh/aot/*.node', 'opt/dsh/node_modules/**/*.node'))
    # Only the disposable image has this private CRIU installation. Keep
    # its loader, dependencies and Python startup extensions in the same
    # signed-page pack as the exact image that supplies them.
    if (root/'opt/checkpoint/criu').is_file():
        patterns.extend(('opt/checkpoint/criu', 'opt/checkpoint/*.so*'))
        for module in ('_posixsubprocess', '_socket', '_hashlib', '_json', '_struct',
                       '_blake2', 'binascii', 'fcntl', 'select', 'termios', 'math'):
            patterns.append(f'usr/lib/python3.*/lib-dynload/{module}.*.so')
    for pattern in patterns:
        for path in sorted(root.glob(pattern)):
            if path.is_symlink() or not path.is_file():
                continue
            if path.stat().st_ino in seen:
                continue
            with path.open('rb') as f:
                head = f.read(20)
            if head[:6] == b'\x7fELF\x02\x01' and head[18:] == b'\xb7\x00':
                if len(str(path.relative_to(root)).encode()) > 94:
                    raise ValueError('Missing short AOT alias for '+path.name)
                seen.add(path.stat().st_ino)
                yield str(path.relative_to(root))

if __name__ == '__main__':
    names = list(targets(Path(sys.argv[1])))
    if not {'node','git','curl','wget','busybox','ssh','jq','rg'} <= {Path(n).name for n in names} or not any('python3' in n for n in names):
        raise SystemExit('Missing required Alpine ELF files')
    print(*names, sep='\n')
