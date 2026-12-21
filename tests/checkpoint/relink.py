# SPDX-License-Identifier: GPL-2.0-only
"""Relink the sealed API 24 experimental pair offline, without changing EROFS."""
import argparse
import hashlib
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import link

KERNEL = 'fe61fdb134b185a392dc3267ddd1c707b3278bb143b7f653fa6680b8e18fbe42'
ALPINE = 'f3f4bcb187ce510cfbb3e19262b4ff0bd3243ff59d09bc9424cb658e78b842d8'
ALPINE_CRIU = '9e36b0d8bec257ef09cf6b7b89aedcaf8bb9cc9b1483b333acae968d2d1a8b2d'


def beta_bwrap(package):
    # Alpine v3.24/main/aarch64 bubblewrap-static-0.12.0-r0, verified against
    # the distro key from the digest-pinned minirootfs. No setuid bit.
    with tarfile.open(package, 'r:gz', ignore_zeros=True) as archive:
        data = archive.extractfile('usr/bin/bwrap.static').read()
    if hashlib.sha256(data).hexdigest() != '3d6a29d1e1dd6fa3bfe86e936529d2948bdd6e8c63249169bba3667a8c0eb495':
        raise ValueError('Expected verified Alpine ARM64 bubblewrap-static 0.12.0-r0')
    return data


def relink(sdk, alpine, out, profile_check=False, beta=False):
    if beta and profile_check:
        raise ValueError('Synthetic fixtures cannot be used in network Beta builds')
    image_id = link.validate(alpine / 'alpine.erofs', alpine / 'pack')
    if (image_id not in (ALPINE, ALPINE_CRIU)
            or not all((alpine / 'pack' / name).is_file() for name in ('checkpoint-test', 'checkpoint-web'))):
        raise ValueError('Expected experimental Alpine from 50481590767 or 50509649806')
    kernel = (sdk / 'kernel.o').read_bytes()
    if hashlib.sha256(kernel).hexdigest() != KERNEL:
        raise ValueError('Expected experimental kernel from 50355797464')
    # Section offsets are specific to the exact verified ELF above.
    archive = kernel[0xc036c8:0xc036c8 + 0x4f4200]
    helpers = runpy.run_path(str(link.HS / 'scripts/refresh-mobile-initramfs.py'))
    entries = helpers['read_cpio'](archive)
    init = entries['init'][1]
    anchor = b'    mount -o move /lower /newroot/.uml-lower || exit 1'
    if init.count(anchor) != 1:
        raise ValueError('Unexpected overlay layout')
    files = {'reuse/' + name: (mode, (HERE / name).read_bytes())
             for name, mode in [('boot.py', 0o644), ('barrier.cjs', 0o644), ('bridge.py', 0o755)]}
    for name in ('session_agent.py', 'dsh_service.py', 'preview.py', 'mobile.yml'):
        files[name] = (0o644, (ROOT / 'native/terminal' / name).read_bytes())
    early = runpy.run_path(str(HERE / 'early_init.py'))['build']
    files['checkpoint-init'] = (0o755, early(ROOT / 'rootfs/init'))
    if profile_check:
        files['reuse/profile-check.cjs'] = (0o644, (HERE / 'profile-check.cjs').read_bytes())
    # Only populate a new experiment's upper layer. Never alter lower files,
    # a daily image, or any disk with a pre-existing checkpoint.
    install = b"""    test -x /lower/opt/checkpoint/criu || exit 1
    if [ ! -f /state/reuse-installed ]; then
        [ ! -e /newroot/var/lib/dsh-checkpoint ] || exit 1
        cp /checkpoint-init /newroot/sbin/init || exit 1
        cp /reuse/* /newroot/opt/checkpoint/ || exit 1
        cp /session_agent.py /dsh_service.py /preview.py /mobile.yml /newroot/opt/dsh/ || exit 1
        echo ready >/state/reuse-installed || exit 1
    fi
"""
    if beta:
        # Install only versioned system files, never a user directory. An
        # interrupted package update retries before the next switch_root.
        files['reuse/beta'] = (0o644, (image_id + '\n').encode())
        files['koffi-musl.cjs'] = (0o644, (ROOT / 'dsh/koffi-musl.cjs').read_bytes())
        files['bwrap'] = (0o755, beta_bwrap(ROOT / '.work/sandbox/bwrap.apk'))
        revision_files = hashlib.sha256()
        for name, (_, data) in sorted(files.items()):
            revision_files.update(name.encode() + b'\0' + hashlib.sha256(data).digest())
        files['beta-version'] = (0o644, revision_files.hexdigest().encode() + b'\n')
        install = b"""    test -x /lower/opt/checkpoint/criu || exit 1
    test ! -e /newroot/opt/checkpoint/profile-check.cjs || exit 1
    test ! -e /state/reuse-installed || exit 1
    if [ ! -f /state/dsh-beta-version ] || [ "$(cat /beta-version)" != "$(cat /state/dsh-beta-version)" ]; then
        echo updating >/state/dsh-beta-version || exit 1
        sync
        for src in /reuse/* /session_agent.py /dsh_service.py /preview.py /mobile.yml /checkpoint-init /koffi-musl.cjs /bwrap; do
            case "$src" in
                /reuse/*) dst=/newroot/opt/checkpoint/${src##*/} ;;
                /koffi-musl.cjs) dst=/newroot/opt/dsh/node_modules/@koromix/koffi-linux-arm64/index.js ;;
                /bwrap) dst=/newroot/usr/bin/bwrap ;;
                /checkpoint-init) dst=/newroot/sbin/init ;;
                *) dst=/newroot/opt/dsh/${src##*/} ;;
            esac
            cp "$src" "$dst" || exit 1
        done
        sync
        cp /beta-version /state/dsh-beta-version || exit 1
        sync
    fi
"""
    files['init'] = (0o755, init.replace(anchor, install + anchor))
    updated = helpers['write_cpio'](helpers['overlay'](entries, files))
    revision = hashlib.sha256(updated).hexdigest()
    with tempfile.TemporaryDirectory(dir=ROOT / '.work') as temp:
        copy = Path(temp) / 'sdk'
        shutil.copytree(sdk, copy, symlinks=True)
        (copy / 'kernel.o').write_bytes(helpers['replace_ramdisk'](kernel, archive, updated))
        link.link(copy, alpine, out, checkpoint_revision=revision, checkpoint_beta=beta)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sdk', type=Path)
    parser.add_argument('alpine', type=Path)
    parser.add_argument('out', type=Path)
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument('--beta', action='store_true', help='Network Beta with its own persistent disk')
    variant.add_argument('--profile-check', action='store_true',
                        help='Seed and verify synthetic records on a dedicated offline test disk')
    args = parser.parse_args()
    relink(args.sdk.resolve(), args.alpine.resolve(), args.out.resolve(), args.profile_check, args.beta)
