#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build and inspect a distribution APP without signing keys or a device."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

from build import ROOT, PACKAGES, LIB, MANIFEST, DISK, LIBRARIES, digest, stage
from audit import audit

APP = ROOT / 'build/outputs/default/DSHLinux-unsigned.app'
MODULE = 'DSHLinux.hap'


def check_runtime(manifest):
    if any(v for k, v in manifest.items() if k.startswith('checkpoint')):
        raise ValueError('Use a regular build without experimental checkpoint or Beta data')
    bindings = manifest.get('aot', {})
    package = '/opt/dsh/node_modules/@koromix/koffi-linux-arm64/'
    if package + 'linux_arm64/koffi.node' in bindings or package + 'musl_arm64/koffi.node' not in bindings:
        raise ValueError('Rebuild Alpine with the musl-only Koffi binding before distribution')
    if '/usr/bin/bwrap' not in bindings:
        raise ValueError('Rebuild Alpine with Bubblewrap before distribution')


def check_module(meta, version):
    app, module = meta['app'], meta['module']
    if (app.get('debug') is not False or app['bundleName'] != 'cn.garychang.dshlinux'
            or module['name'] != 'entry' or module['mainElement'] != 'EntryAbility'
            or any(app[k] != version[k] for k in ('bundleName', 'versionName', 'versionCode'))):
        raise ValueError('Unexpected distribution identity, version or build mode')
    if {p['name'] for p in module['requestPermissions']} != {
            'ohos.permission.INTERNET', 'ohos.permission.GET_NETWORK_INFO'}:
        raise ValueError('Check distribution permissions')


def expected_digest(source, name, directory):
    # Hvigor removes symbols from packaged native libraries in release mode.
    # Reproduce that exact transformation using the selected HarmonyOS NDK.
    with source.open(name) as stream:
        if name not in LIBRARIES:
            return digest(stream)
        library = directory / 'reference.so'
        with library.open('wb') as out:
            shutil.copyfileobj(stream, out, 1024 * 1024)
    strip = Path(os.environ['DEVECO_SDK_HOME']) / 'default/openharmony/native/llvm/bin/llvm-strip'
    subprocess.run([strip, '--strip-all', library], check=True)
    with library.open('rb') as stream:
        return digest(stream)


def inspect_pack(path, runtime, directory):
    expected = json.loads((ROOT/'AppScope/app.json5').read_text())['app']
    with ZipFile(path) as pack:
        if sorted(pack.namelist()) != sorted((MODULE, 'pack.info', 'pac.json')):
            raise ValueError('Unexpected APP contents')
        hap = directory / MODULE
        with pack.open(MODULE) as src, hap.open('xb') as dest:
            shutil.copyfileobj(src, dest, 1024*1024)
    with ZipFile(hap) as z, ZipFile(runtime) as source:
        check_module(json.loads(z.read('module.json')), expected)
        check_runtime(json.loads(z.read(MANIFEST)))
        if ('ets/sourceMaps.map' in z.namelist() or b'dsh_tcp_ports' not in z.read(LIB+'libharmosail_net.so')
                or b'terminalTcpPorts' not in z.read(LIB+'libharmosail.so')):
            raise ValueError('Check release source maps and port mapping support')
        names = [MANIFEST, DISK] + LIBRARIES + [
            n for n in source.namelist() if n.startswith('resources/rawfile/native-licenses/')]
        for name in names:
            with z.open(name) as a:
                if digest(a) != expected_digest(source, name, directory):
                    raise ValueError('Modified runtime member: ' + name)
    audit(hap)
    return expected['versionName']


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', required=True, type=Path)
    args = parser.parse_args()
    with ZipFile(args.runtime) as source:
        check_runtime(json.loads(source.read(MANIFEST)))
    subprocess.run(['ohpm', 'install'], cwd=ROOT, check=True)
    with stage(args.runtime):
        subprocess.run(['hvigorw', '--mode', 'project', '-p', 'product=default', '-p',
                        'buildMode=release', 'assembleApp', '--no-daemon'], cwd=ROOT, check=True)
    PACKAGES.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=PACKAGES) as tmp:
        directory = Path(tmp)
        candidate = directory / 'candidate.app'
        shutil.copyfile(APP, candidate)
        version = inspect_pack(candidate, args.runtime, directory)
        output = PACKAGES / f'DSHLinux-{version}-release-unsigned.app'
        candidate.replace(output)
        with output.open('rb') as f:
            output.with_suffix('.app.sha256').write_text(f'{digest(f)}  {output.name}\n')
        print('Verified unsigned release APP', output)


if __name__ == '__main__':
    main()
