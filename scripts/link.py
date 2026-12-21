#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Link the ARM64 CI outputs to the target NDK, then stage a checked runtime."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile
from build import ROOT, RAW, LIBRARIES, MANIFEST, DISK, digest

HS = ROOT/'third_party/HarmoSail'


def validate(image, pack):
    release = json.loads((pack/'release.json').read_bytes())
    with image.open('rb') as stream:
        if release['system_sha256'] != digest(stream):
            raise ValueError('AOT pack is for a different image')
    if not {'/usr/bin/node', '/bin/busybox'} <= release['inputs'].keys():
        raise ValueError('Missing Node or BusyBox AOT code')
    return release['system_sha256']


def link(sdk, alpine, output, wide=True, *, checkpoint_revision=None, checkpoint_beta=False):
    pack = alpine/'pack'
    image = alpine/'alpine.erofs'
    sha = validate(image, pack)
    ndk = Path(os.environ['DEVECO_SDK_HOME'])/'default/openharmony/native'
    env = dict(os.environ, HARMOSAIL_AOT_PACK=str(pack), HARMOSAIL_SIGNED_PAGE_HINTS='1',
               HARMOSAIL_SIGNED_SHORT_STEP_BACKOFF='1')
    for name in ('HARMOSAIL_COMPLETE_BACKEND', 'HARMOSAIL_VIRGL_PREFIX', 'HARMOSAIL_AOT_BENCH_TOGGLE'):
        env.pop(name, None)
    output.mkdir(parents=True, exist_ok=True)
    linker = Path(__file__).with_name('engine.py')
    subprocess.run([sys.executable, linker, *([] if wide else ['--stock-cache']), sdk, output/'libharmosail_linux.so',
                    '--ndk', ndk], env=env, check=True)
    for lib, required in [('linux', ('libharmosail_blocks.so', 'harmosail_set_aot_enabled')),
                          ('net', ('dsh_tcp_ports',)),
                          ('blocks', ('harmosail_aot_bind_disk', 'harmosail_aot_enters'))]:
        table = subprocess.check_output([ndk/'llvm/bin/llvm-readelf', '--dyn-syms', '-d', '--wide',
                                         output/f'libharmosail_{lib}.so'], text=True)
        if not all(symbol in table for symbol in required):
            raise ValueError(f'{lib} missing AOT support')
    compressed = output/'alpine.erofs.zst'
    subprocess.run(['zstd','-q','-f','-T0','-5',image,'-o',compressed],check=True)
    notices = {p.name: p for p in (HS/'third_party/network-licenses').glob('*.txt')}
    notices['DeepSeek-Harness-LICENSE.txt'] = HS/'third_party/dsh/LICENSE-DSH'
    notices['Kernarium-LICENSE.txt'] = HS/'third_party/kernarium/LICENSE'
    for name in ('LICENSE','NOTICE'):
        notices['arm64emu-user-'+name+'.txt'] = HS/'third_party/arm64emu-user'/name
    for name in ('LICENSE','COPYRIGHT'):
        notices['libslirp-'+name+'.txt'] = sdk/'net'/name
    inputs = json.loads((pack/'release.json').read_bytes())['inputs']
    with compressed.open('rb') as data:
        stored_sha = digest(data)
    size = image.stat().st_size
    metadata = {}
    if (pack/'checkpoint-beta').is_file():
        checkpoint_beta = True
        checkpoint_revision = sha
    if checkpoint_beta:
        if not checkpoint_revision or not (pack/'checkpoint-test').is_file():
            raise ValueError('Beta requires an isolated, revision-bound Web runtime')
        metadata['checkpointBeta'] = True
    if checkpoint_revision:
        if not (pack/'checkpoint-web').is_file():
            raise ValueError('Expected an isolated Web experiment')
        metadata['checkpointRevision'] = checkpoint_revision
    with ZipFile(output/'runtime.tmp', 'w') as archive:
        archive.writestr('format', 'dsh-alpine-aot-v1')
        archive.writestr(MANIFEST, json.dumps(dict(**metadata, size=size,allocated=size,sha256=sha,
                                                    checkpointTest=(pack/'checkpoint-test').is_file(),
                                                    checkpointWeb=(pack/'checkpoint-web').is_file(),
                                                    aot=inputs, compressedSha256=stored_sha, compressed=compressed.stat().st_size)))
        archive.write(compressed, DISK)
        for path in LIBRARIES:
            archive.write(output/Path(path).name, path)
        for name, path in notices.items():
            archive.write(path, RAW+'native-licenses/'+name)
    (output/'runtime.tmp').replace(output/'runtime.zip')
    print(output/'runtime.zip')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sdk', type=Path)
    parser.add_argument('alpine', type=Path)
    parser.add_argument('--out', type=Path, default=ROOT/'.work/linked')
    parser.add_argument('--stock-cache', action='store_true', help='Use the upstream 512-slot cache for comparison')
    args = parser.parse_args()
    link(args.sdk.resolve(), args.alpine.resolve(), args.out.resolve(), not args.stock_cache)
