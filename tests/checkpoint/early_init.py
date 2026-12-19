# SPDX-License-Identifier: GPL-2.0-only
"""Start only the isolated controller in parallel with device and network setup."""
from pathlib import Path
import sys


def build(source):
    script = source.read_text()
    proc = 'mount -t proc proc /proc\n'
    run = 'mount -t tmpfs -o mode=755,nosuid,nodev tmpfs /run\n'
    init = 'exec /bin/busybox init\n'
    if (any(script.count(line) != 1 for line in (proc, run, init)) or
            not script.index(proc) < script.index(run) < script.index(init) or
            '/opt/checkpoint/' in script):
        raise ValueError('Unexpected guest init sequence')
    # /run is a fresh, root-owned tmpfs. The controller can import modules
    # now, but must not remove the default route until ifconfig has finished.
    script = script.replace(proc, proc + 'read -r proc_time rest </proc/uptime\n')
    script = script.replace(run, run + '''read -r launch_time rest </proc/uptime
DSH_INIT_TIMES="$proc_time $launch_time" /usr/bin/python3 -I -S -B /opt/checkpoint/boot.py </dev/null >/dev/null 2>&1 &
''')
    return script.replace(init, ': >/run/checkpoint-setup\n' + init).encode()


if __name__ == '__main__':
    path = Path(sys.argv[1])
    path.write_bytes(build(path))
