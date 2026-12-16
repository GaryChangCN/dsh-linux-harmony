#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Receive an encrypted SDK or Alpine image from a reviewed revision of this project."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import tarfile
from zipfile import ZipFile

from build import ROOT, digest

REPO = 'GaryChangCN/dsh-linux-harmony'
WORKFLOW = '.github/workflows/full-hap.yml'


def metadata(path):
    for attempt in range(4):
        try:
            return json.loads(subprocess.check_output(
                ['gh', 'api', f'repos/{REPO}/actions/{path}'], timeout=45, stderr=subprocess.PIPE))
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def artifact_for(run_id, component, pin):
    run = metadata(f'runs/{run_id}')
    if (run['head_sha'] != pin or run['path'] != WORKFLOW or run['conclusion'] not in ('success', 'failure')
            or run['event'] != 'workflow_dispatch'):
        raise ValueError('Expected a manual run at the pinned commit')
    entries = metadata(f'runs/{run_id}/artifacts')['artifacts']
    candidates = [a for a in entries if a['name'] == component and not a['expired']]
    if len(candidates) != 1 or not candidates[0].get('digest', '').startswith('sha256:'):
        raise ValueError('Expected one unexpired component with a SHA-256 digest')
    return candidates[0]


def download(artifact, dest, output, jobs, block=None):
    """Resume interrupted transfers. Only a verified archive can be decrypted."""
    total = artifact['size_in_bytes']
    directory = dest / f"chunks-{artifact['id']}"
    if block is None:
        # Keep the original chunk layout when resuming an older transfer.
        small = dest / f"chunks-{artifact['id']}-2m"
        if small.exists() or (not directory.exists() and jobs >= 8):
            directory, block = small, 2 * 1024 * 1024
        else:
            block = 4 * 1024 * 1024
    directory.mkdir(exist_ok=True)
    endpoint = f"repos/{REPO}/actions/artifacts/{artifact['id']}/zip"

    def fetch(begin):
        end = min(total, begin + block)
        path = directory / str(begin)
        stalled = 0
        for _ in range(16):
            offset = begin + (path.stat().st_size if path.exists() else 0)
            if offset == end:
                return path
            if offset > end:
                raise ValueError(f'Unexpected byte range at {path}')
            if stalled >= 6:
                break
            if stalled:
                time.sleep(2 ** stalled)
            with path.open('ab') as target:
                try:
                    subprocess.run(['gh', 'api', '-H', f'Range: bytes={offset}-{end-1}', endpoint],
                                   stdout=target, stderr=subprocess.PIPE, timeout=150, check=True)
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                    # The redirect can expire mid-stream. Preserve bytes already written.
                    pass
            stalled = 0 if begin + path.stat().st_size > offset else stalled + 1
            if path.stat().st_size == end - begin:
                return path
        raise RuntimeError(f'Incomplete range at offset {begin}. Run again to resume.')

    with ThreadPoolExecutor(max_workers=jobs) as pool, output.open('wb') as out:
        for part in pool.map(fetch, range(0, total, block)):
            with part.open('rb') as stream:
                shutil.copyfileobj(stream, out, 1024 * 1024)
    return directory


def receive(run_id, component, pin, keys, jobs=4):
    artifact = artifact_for(run_id, component, pin)
    dest = ROOT / '.work/cloud' / str(run_id) / component
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / 'payload'
    if target.exists():
        raise FileExistsError(target)
    archive = dest / 'sealed.zip'
    with tempfile.TemporaryDirectory(dir=dest) as directory:
        tmp = Path(directory)
        if not archive.exists():
            print('Downloading encrypted artifact...', flush=True)
            source = tmp/'incoming'
            chunks = download(artifact, dest, source, jobs)
        else:
            source = archive
        with source.open('rb') as data:
            if (source.stat().st_size != artifact['size_in_bytes']
                    or 'sha256:' + digest(data) != artifact['digest']):
                raise ValueError('Encrypted archive size or SHA-256 mismatch')
        if source != archive:
            source.rename(archive)
            shutil.rmtree(chunks)
        with ZipFile(archive) as z, z.open(component+'.cms') as src, (tmp/'input.cms').open('wb') as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        decoded = tmp/'payload.tar.zst'
        subprocess.run(['openssl', 'cms', '-decrypt', '-binary', '-inform', 'DER', '-in', tmp/'input.cms',
                        '-recip', keys/'cert.pem', '-inkey', keys/'key.pem', '-out', decoded], check=True)
        unpack = tmp/'out'
        unpack.mkdir()
        subprocess.run(['zstd', '-d', decoded, '-o', tmp/'payload.tar'], check=True)
        with tarfile.open(tmp/'payload.tar') as tar:
            tar.extractall(unpack, filter='data')
        expected = {'kernel': ('sdk/kernel.o', 'sdk/blocks/bridge.cpp'),
                    'alpine': ('alpine.erofs', 'pack/release.json', 'pack/blob.bin'),
                    'timings': ('timings.json',),
                    'hap': ('DSHLinux-unsigned.hap', 'DSHLinux-unsigned.hap.sha256')}
        for key in expected[component]:
            if not (unpack/key).stat().st_size:
                raise ValueError('Missing component: ' + key)
        unpack.rename(target)
    return target


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=int)
    parser.add_argument('component', choices=('alpine', 'kernel', 'hap', 'timings'))
    parser.add_argument('--ref', default='HEAD', help='Local reviewed git revision of the workflow run')
    parser.add_argument('--keys', type=Path, default=ROOT/'.local/transfer')
    parser.add_argument('--jobs', type=int, choices=range(1, 33), default=4, metavar='1..32')
    params = parser.parse_args()
    pin = subprocess.check_output(['git', 'rev-parse', '--verify', params.ref+'^{commit}'], cwd=ROOT, text=True).strip()
    print(receive(params.run, params.component, pin, params.keys, params.jobs))
