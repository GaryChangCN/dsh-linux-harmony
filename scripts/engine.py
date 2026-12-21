#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build the DSH mixed engine with a larger per-vCPU page identification cache."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HS = Path(__file__).resolve().parents[1]/'third_party/HarmoSail'


def adapt_network(sdk, scripts):
    # Use the exact sealed provider, never modify the SDK or the submodule.
    source = (sdk/'net/provider.c').read_text()
    if source != (HS/'kernel/uml/full/network/provider.c').read_text():
        raise ValueError('Network provider does not match the pinned HarmoSail revision')

    def replace_once(text, old, new):
        if text.count(old) != 1:
            raise ValueError('Recheck the HarmoSail network provider contract')
        return text.replace(old, new)

    source = replace_once(source, 'static void close_locked(void)\n{',
                          (HS.parents[1]/'runtime/ports.c').read_text() +
                          '\nstatic void close_locked(void)\n{\n    memset(ports, 0, sizeof(ports));')
    source = replace_once(source, 'struct in_addr loopback = { .s_addr = htonl(INADDR_LOOPBACK) };', '')
    source = replace_once(source, 'slirp_add_hostfwd(nat, 0, loopback, 8080, cfg.vdhcp_start, 8080)',
                          'listen_locked(8080, 8080)')
    (scripts/'provider.c').write_text(source)
    linker = scripts/'link-uml-network.py'
    linker.write_text(replace_once(linker.read_text(), "sdk/'net/provider.c'", "Path(__file__).with_name('provider.c')"))
    # GLib's .pc file records absolute paths. Resolve the temporary .work
    # symlink before building and isolate caches created with stale paths.
    glib = scripts/'build-ohos-glib.sh'
    recipe = replace_once(glib.read_text(), 'cache=$root/.work/ohos-network',
                          'cache=$(cd "$root/.work" && pwd -P)/ohos-network')
    glib.write_text(replace_once(recipe, 'work=$cache/build-$key', 'work=$cache/dsh-build-$key'))


def link(args, env, wide=True):
    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp)
        shutil.copytree(HS/'scripts', copy/'scripts')
        adapt_network(Path(args[0]), copy/'scripts')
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
        if wide:
            source.write_text(text.replace(match, match.replace('512', '16384')))
        subprocess.run([sys.executable, copy/'scripts/link-uml-target.py', *args], env=env, check=True)


if __name__ == '__main__':
    args = sys.argv[1:]
    stock = args[0] == '--stock-cache'
    link(args[1:] if stock else args, os.environ, not stock)
