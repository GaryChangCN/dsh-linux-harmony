#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Sign a debug HAP for a verified USB device or an existing single-device Profile."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from zipfile import ZipFile

from build import PACKAGES, DISK, LIBRARIES, ROOT, digest

BUNDLE = 'cn.garychang.dshlinux'


def checked(*args):
    process = subprocess.run(args, capture_output=True)
    if process.returncode:
        raise RuntimeError(f'{Path(args[0]).name} failed ({process.returncode})')
    return process.stdout


def device():
    targets = checked('hdc', 'list', 'targets').decode().split()
    if len(targets) != 1 or targets[0] == '[Empty]':
        raise ValueError('Connect exactly one trusted USB device.')
    return targets[0]


def verify_inputs(hap, profile, cert, target):
    with ZipFile(hap) as archive:
        app = json.loads(archive.read('module.json'))['app']
        if app['bundleName'] != BUNDLE or not app.get('debug'):
            raise ValueError('Expected a DSH Linux debug build.')
        for name in [DISK, *LIBRARIES]:
            if not archive.getinfo(name).file_size:
                raise ValueError('Incomplete runtime')
    with hap.open('rb') as f:
        if digest(f) != hap.with_suffix('.hap.sha256').read_text().split()[0]:
            raise ValueError('The input HAP digest does not match.')
    info = json.loads(checked('openssl', 'smime', '-verify', '-inform', 'DER', '-noverify', '-in', profile))
    if info['type'] != 'debug' or info['bundle-info']['bundle-name'] != BUNDLE:
        raise ValueError('The debug Profile must match ' + BUNDLE)
    if not info['validity']['not-before'] <= time.time() < info['validity']['not-after']:
        raise ValueError('Profile is outside its validity period.')
    required = ''.join(info['bundle-info']['development-certificate'].split())
    if not required or required not in ''.join(cert.read_text().split()):
        raise ValueError('Profile and certificate do not match.')
    api = app['minAPIVersion'] % 1000
    if target is None:
        devices = info['debug-info']['device-ids']
        if len(devices) != 1 or not devices[0]:
            raise ValueError('Offline signing requires a single-device debug Profile.')
        return api
    output = checked('hdc', '-t', target, 'shell', 'bm', 'get', '-u').decode().split()
    if not output or output[-1] not in info['debug-info']['device-ids']:
        raise ValueError('The connected device is not registered in the debug Profile.')
    level = checked('hdc', '-t', target, 'shell', 'param', 'get', 'const.ohos.apiversion').strip()
    if not level.isdigit():
        raise ValueError('Cannot read the connected device API level.')
    if int(level) < api:
        raise ValueError(f'HAP requires API {api}, connected device has API {int(level)}.')
    return api


def sign(args):
    hap = PACKAGES/'DSHLinux-unsigned.hap'
    target = None if args.offline else device()
    api = verify_inputs(hap, args.profile, args.cert, target)
    tool = Path(os.environ['DEVECO_SDK_HOME'])/'default/openharmony/toolchains/lib/hap-sign-tool.jar'
    dest = PACKAGES/'DSHLinux-debug-signed.hap'
    with tempfile.TemporaryDirectory(dir=PACKAGES) as directory:
        tmp = Path(directory)
        pwd = args.password_file.read_text().strip()
        if not re.fullmatch(r'[a-zA-Z0-9_@+.%!=:/#-]+', pwd):
            raise ValueError('Unsupported password file format')
        params = tmp/'args'
        params.write_text(f'-jar\n"{tool}"\nsign-app\n-keyPwd\n"{pwd}"\n-keystorePwd\n"{pwd}"\n')
        signed = tmp/'signed.hap'
        try:
            checked('java', '@'+str(params), '-mode', 'localSign', '-keyAlias', args.alias,
                    '-signAlg', 'SHA256withECDSA', '-compatibleVersion', str(api), '-keystoreFile', args.store,
                    '-appCertFile', args.cert, '-profileFile', args.profile, '-inFile', hap, '-outFile', signed)
        finally:
            params.unlink(missing_ok=True)
        checked('java', '-jar', tool, 'verify-app', '-inFile', signed, '-outCertChain', tmp/'chain.cer',
                '-outProfile', tmp/'embedded.p7b')
        if (tmp/'embedded.p7b').read_bytes() != args.profile.read_bytes():
            raise ValueError('Unexpected embedded Profile')
        with ZipFile(hap) as original, ZipFile(signed) as result:
            for item in (DISK, 'ets/modules.abc'):
                with original.open(item) as before, result.open(item) as after:
                    if digest(before) != digest(after):
                        raise ValueError('Payload mismatch after signing')
        signed.replace(dest)
        with dest.open('rb') as f:
            checksum = digest(f)
        dest.with_suffix('.hap.sha256').write_text(f'{checksum}  {dest.name}\n')
        print('Verified', dest)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline', action='store_true',
                        help='Use an existing single-device debug Profile without installing')
    parser.add_argument('--profile', type=Path, default=ROOT/'.local/debug.p7b')
    parser.add_argument('--cert', type=Path, required=True)
    parser.add_argument('--store', type=Path, required=True)
    parser.add_argument('--alias', required=True)
    parser.add_argument('--password-file', type=Path, required=True)
    sign(parser.parse_args())
