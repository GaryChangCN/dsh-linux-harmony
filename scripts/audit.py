#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check UMLAOT16 records in the packaged executable against the Alpine manifest."""
from collections import Counter
import json
from pathlib import Path
from struct import unpack_from
from zipfile import ZipFile
import sys

from build import DISK, MANIFEST, LIB, digest

REQUIRED = {'git', 'curl', 'wget', 'ssh', 'node', 'busybox', 'bash', 'jq', 'rg'}


def check_records(blocks, system, expected):
    # Match the signed-page layout in HarmoSail's verify-debian-aot-hap.py.
    if blocks[:6] != b'\x7fELF\x02\x01' or unpack_from('<H', blocks, 18)[0] != 183:
        raise ValueError('Expected AArch64 ELF')
    start, = unpack_from('<Q', blocks, 32)
    stride, count = unpack_from('<HH', blocks, 54)
    hits = Counter()
    units = Counter()
    for i in range(count):
        kind, flags, offset, _, _, length = unpack_from('<IIQQQQ', blocks, start + i*stride)
        if kind != 1 or not flags & 1:
            continue
        if flags & 2:
            raise ValueError('Writable code in the AOT library')
        for pos in range((offset+4095) & ~4095, offset+length, 4096):
            if blocks[pos:pos+8] != b'UMLAOT16':
                continue
            version, header, libraries, record, entry = unpack_from('<5I', blocks, pos+8)
            if (version, libraries) != (3, 1) or record != header or record < 256 or pos+entry >= offset+length:
                raise ValueError('Invalid AOT header')
            if blocks[pos+176:pos+208].hex() != system:
                raise ValueError('AOT image digest mismatch')
            at = pos+record
            path = blocks[at:at+96].partition(b'\0')[0].decode()
            if expected.get(path) != blocks[at+96:at+128].hex():
                raise ValueError('AOT input digest mismatch')
            total, steps = unpack_from('<II', blocks, at+192)
            if steps > total:
                raise ValueError('Malformed AOT instruction counts')
            hits[path] += total-steps
            units[path] += 1
    if set(units) != set(expected):
        raise ValueError('Incomplete AOT library')
    names = {Path(path).name for path in hits if hits[path]}
    if REQUIRED - names or not any(name.startswith('libpython3') or name.startswith('python3.') for name in names):
        raise ValueError(f'Required AOT programs missing: {sorted(REQUIRED - names)}')
    return units


def audit(path):
    with ZipFile(path) as hap:
        manifest = json.loads(hap.read(MANIFEST))
        if hap.getinfo(DISK).file_size != manifest['compressed']:
            raise ValueError('Runtime size mismatch')
        with hap.open(DISK) as disk:
            if digest(disk) != manifest['compressedSha256']:
                raise ValueError('Compressed Alpine digest mismatch')
        units = check_records(hap.read(LIB+'libharmosail_blocks.so'), manifest['sha256'], manifest['aot'])
        print(f'Verified {sum(units.values())} AOT units from {len(units)} Alpine ELF files')


if __name__ == '__main__':
    audit(Path(sys.argv[1]))
