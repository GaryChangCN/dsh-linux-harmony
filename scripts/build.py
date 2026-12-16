#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build the native project, optionally staging a linked Alpine runtime."""
import argparse
from contextlib import ExitStack, contextmanager, nullcontext
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / 'entry'
LIB = 'libs/arm64-v8a/'
RAW = 'resources/rawfile/'
DISK = RAW + 'runtime/alpine.erofs.zst'
MANIFEST = RAW + 'runtime/manifest.json'
LIBRARIES = [LIB + 'libharmosail_' + n + '.so' for n in ('linux', 'blocks', 'net', 'virtio')]
OUT = ENTRY / 'build/default/outputs/default/DSHLinux-unsigned.hap'
PACKAGES = ROOT / '.work/packages'


def verify_disk(path, manifest):
    """Check the actual decompressed EROFS, without writing a second system image."""
    sha = hashlib.sha256()
    size = 0
    with subprocess.Popen(['zstd', '-dqc', path], stdout=subprocess.PIPE) as decoder:
        for data in iter(lambda: decoder.stdout.read(1024 * 1024), b''):
            if not size and data[1024:1028] != b'\xe2\xe1\xf5\xe0':
                decoder.kill()
                raise ValueError('Expected a Alpine EROFS superblock')
            size += len(data)
            if size > manifest['size']:
                decoder.kill()
                raise ValueError('Image exceeds declared size')
            sha.update(data)
        if decoder.wait() or size != manifest['size'] or sha.hexdigest() != manifest['sha256']:
            raise ValueError('Alpine image integrity check failed')


def digest(stream):
    h = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
        h.update(chunk)
    return h.hexdigest()


def save_package(full):
    """Keep a verified runtime build even if a subsequent --check cleans Hvigor's output."""
    PACKAGES.mkdir(parents=True, exist_ok=True)
    path = PACKAGES / ('DSHLinux-unsigned.hap' if full else 'DSHLinux-check-only.hap')
    with ZipFile(OUT) as hap:
        info = json.loads(hap.read('module.json'))
        if info['app']['bundleName'] != 'cn.garychang.dshlinux':
            raise ValueError('Incorrect application ID')
        if {p['name'] for p in info['module']['requestPermissions']} != {
                'ohos.permission.INTERNET', 'ohos.permission.GET_NETWORK_INFO'}:
            raise ValueError('Unexpected permission list')
        if not full and any(item in hap.namelist() for item in [DISK, MANIFEST, *LIBRARIES]):
            raise ValueError('Unexpected runtime in compile-only build')
    with tempfile.TemporaryDirectory(dir=PACKAGES) as tmp:
        staged = Path(tmp) / path.name
        shutil.copyfile(OUT, staged)
        with staged.open('rb') as f:
            checksum = digest(f)
        staged.replace(path)
        path.with_suffix('.hap.sha256').write_text(f'{checksum}  {path.name}\n')
    return path


@contextmanager
def stage(source):
    with ZipFile(source) as hap, ExitStack() as cleanup:
        if hap.read('format') != b'dsh-alpine-aot-v1':
            raise ValueError('Expected a linked Alpine runtime')
        manifest = json.loads(hap.read(MANIFEST))
        if (not re.fullmatch('[a-f0-9]{64}', manifest.get('sha256', ''))
                or manifest['compressed'] != hap.getinfo(DISK).file_size
                or not 0 < manifest['allocated'] <= manifest['size'] + 4096):
            raise ValueError('Invalid Alpine manifest')
        notices = [n for n in hap.namelist() if re.fullmatch(RAW + 'native-licenses/[a-zA-Z0-9_.+-]+', n)]
        if RAW + 'native-licenses/DeepSeek-Harness-LICENSE.txt' not in notices:
            raise ValueError('Expected an Alpine build with DeepSeek Harness')
        for name in LIBRARIES + [MANIFEST, DISK] + notices:
            path = (ENTRY if name.startswith(LIB) else ENTRY / 'src/main') / name
            if not path.parent.exists():
                path.parent.mkdir(parents=True)
                cleanup.callback(path.parent.rmdir)
            with hap.open(name) as src, path.open('xb') as dest:
                cleanup.callback(path.unlink)
                shutil.copyfileobj(src, dest, 1024 * 1024)
            if name.startswith(LIB):
                with path.open('rb') as stream:
                    header = stream.read(20)
                if header[:5] != b'\x7fELF\x02' or header[18:] != b'\xb7\x00':
                    raise ValueError('Expected an ARM64 shared object')
            elif name == DISK:
                verify_disk(path, manifest)
        yield
        with ZipFile(OUT) as result:
            if result.getinfo(DISK).compress_type != ZIP_STORED:
                raise ValueError('The image must be accessible by raw file descriptor')
            for name in LIBRARIES + [MANIFEST, DISK] + notices:
                if result.getinfo(name).file_size == 0:
                    raise ValueError('Empty runtime component')
            with result.open(DISK) as new, hap.open(DISK) as old:
                if digest(new) != digest(old):
                    raise ValueError('Alpine image changed during packaging')


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--runtime', type=Path, help='Linked Alpine archive from scripts/link.py')
    mode.add_argument('--check', action='store_true', help='Compile without a runtime, for development only')
    args = parser.parse_args()
    def run(*cmd):
        subprocess.run(cmd, cwd=ROOT, check=True)
    run('ohpm', 'install')
    with stage(args.runtime) if args.runtime else nullcontext():
        run('hvigorw', '--mode', 'module', '-p', 'module=entry@default', '-p', 'product=default',
            '-p', 'buildMode=debug', 'assembleHap', '--no-daemon')
    if args.runtime:
        from audit import audit
        audit(OUT)
    package = save_package(bool(args.runtime))
    print('Complete runtime' if args.runtime else 'Compile check only (no Linux)', package)


if __name__ == '__main__':
    main()
