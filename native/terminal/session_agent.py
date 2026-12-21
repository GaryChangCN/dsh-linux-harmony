#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Private serial PTY broker. Run as the console's logged-in user, never a TCP service."""
import base64
import errno
import fcntl
import json
import os
import selectors
import signal
import struct
import termios
import time
import tty
from dsh_service import DshService
from pathlib import Path

PREFIX = b'\x1eHS1 '
MAX_SESSIONS = 8
MAX_INPUT = 65536


class Session:
    def __init__(self, ident, cwd):
        self.id = ident
        master, slave = os.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 160, 0, 0))
        pid = os.fork()
        if pid == 0:
            try:
                os.close(master)
                os.setsid()
                fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
                for fd in (0, 1, 2):
                    os.dup2(slave, fd)
                if slave > 2:
                    os.close(slave)
                env = dict(os.environ, TERM='xterm-256color')
                for key in ('XDG_VTNR', 'XDG_SESSION_ID'):
                    env.pop(key, None)
                # Shell startup files keep the user's aliases and environment.
                # History is appended after each command, including abnormal app exits.
                env['PROMPT_COMMAND'] = (env.get('PROMPT_COMMAND', '') + '; history -a').lstrip('; ')
                shell = env.get('SHELL', '/bin/bash')
                if not os.path.isfile(shell):
                    shell = '/bin/sh'
                os.chdir(cwd)
                os.execve(shell, [shell, '-i'], env)
            finally:
                os._exit(127)
        os.close(slave)
        os.set_blocking(master, False)
        self.fd, self.pid = master, pid
        self.pending = bytearray()
        self.closing = False
        self.eof = False

    def busy(self):
        # Query only on close, not on every UI refresh. Include background jobs
        # that still belong to this PTY's POSIX session.
        for name in os.listdir('/proc'):
            if not name.isdigit() or int(name) == self.pid:
                continue
            try:
                with open('/proc/' + name + '/stat') as stream:
                    fields = stream.read().rsplit(')', 1)[1].split()
                if int(fields[3]) == self.pid and fields[0] != 'Z':
                    return True
            except (OSError, ValueError, IndexError):
                pass
        return False

    def close(self):
        if self.closing:
            return
        self.closing = True
        try:
            os.killpg(self.pid, signal.SIGHUP)
        except ProcessLookupError:
            pass
        # Closing the PTY also hangs up its foreground process group.
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


def system_info():
    release = {}
    for line in Path('/etc/os-release').read_text().splitlines():
        if '=' in line:
            key, value = line.split('=', 1)
            release[key] = value.strip('"')
    fs = os.statvfs('/')
    mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
    total = int(mem['MemTotal'].split()[0]) * 1024
    available = int(mem.get('MemAvailable', mem['MemFree']).split()[0]) * 1024
    system = os.uname()
    return dict(distribution=release.get('PRETTY_NAME', 'Linux'), kernel=system.release,
                architecture=system.machine, totalBytes=fs.f_blocks*fs.f_frsize,
                usedBytes=(fs.f_blocks-fs.f_bfree)*fs.f_frsize, freeBytes=fs.f_bavail*fs.f_frsize,
                memoryBytes=total, memoryUsedBytes=total-available, cpus=os.cpu_count() or 1)


def main():
    if os.isatty(0):
        tty.setraw(0)
    os.set_blocking(0, False)
    os.set_blocking(1, False)
    sessions = {}
    used_ids = set()
    incoming = bytearray()
    outgoing = bytearray()
    selector = selectors.DefaultSelector()
    selector.register(0, selectors.EVENT_READ)

    def emit(kind, ident='', **values):
        event = dict(kind=kind, id=ident, **values)
        outgoing.extend(PREFIX + json.dumps(event, separators=(',', ':')).encode() + b'\n')

    def remove_fd(session):
        if session.fd >= 0:
            try:
                selector.unregister(session.fd)
            except KeyError:
                pass

    relays = None

    def command(value):
        nonlocal relays
        if not isinstance(value, dict):
            raise ValueError('Invalid request')
        if value.get('op') == 'preview_ports':
            if relays is None:
                from preview import PreviewRelays
                relays = PreviewRelays(selector)
            try:
                relays.sync(value.get('ports'))
                emit('preview_ports', seq=value.get('seq'))
            except (ValueError, OSError):
                emit('preview_ports', seq=value.get('seq'), message='无法连接 Linux 本机端口')
            return
        if value.get('id') == 'dsh':
            dsh.request(value)
            return
        if value.get('op') == 'system_info':
            emit('system_info', info=system_info())
            return
        ident = value.get('id', '')
        if not isinstance(ident, str) or not ident.isdecimal() or len(ident) > 8:
            raise ValueError('Invalid terminal ID')
        op = value.get('op')
        if op == 'open':
            if ident in used_ids or len(sessions) >= MAX_SESSIONS:
                raise ValueError('Terminal limit reached or ID already used')
            session = Session(ident, dsh.root)
            sessions[ident] = session
            used_ids.add(ident)
            selector.register(session.fd, selectors.EVENT_READ, session)
            emit('opened', ident)
            return
        session = sessions.get(ident)
        if session is None or session.closing:
            raise ValueError('Terminal is closed')
        if op == 'write':
            data = base64.b64decode(value.get('data', ''), validate=True)
            if len(session.pending) + len(data) > MAX_INPUT:
                raise ValueError('Terminal input is full')
            session.pending.extend(data)
            emit('accepted', ident, seq=value.get('seq', 0))
        elif op == 'check':
            emit('status', ident, busy=session.busy())
        elif op == 'close':
            remove_fd(session)
            session.close()
            emit('closed', ident)
        else:
            raise ValueError('Unsupported request')

    dsh = DshService(emit)
    observed = None
    emit('ready', limit=MAX_SESSIONS)
    try:
        while True:
            dsh.poll()
            # Wake on the first Web URL instead of waiting for a polling tick.
            # epoll drops closed pipes, but the Python selector retains their IDs.
            current = dsh.process.stdout if dsh.process else None
            if current is not observed:
                if observed is not None:
                    selector.unregister(observed)
                if current is not None:
                    selector.register(current, selectors.EVENT_READ, dsh)
                observed = current
            if outgoing:
                try:
                    count = os.write(1, outgoing[:16384])
                    del outgoing[:count]
                except BlockingIOError:
                    pass
            for session in list(sessions.values()):
                if session.pending and session.fd >= 0:
                    try:
                        count = os.write(session.fd, session.pending)
                        del session.pending[:count]
                    except BlockingIOError:
                        pass
                    except OSError:
                        session.pending.clear()
                if session.eof or session.closing:
                    waited, status = os.waitpid(session.pid, os.WNOHANG)
                    if waited:
                        remove_fd(session)
                        session.close()
                        del sessions[session.id]
                        emit('exited', session.id, code=os.waitstatus_to_exitcode(status))
            for key, mask in selector.select(0.02 if outgoing or any(s.pending for s in sessions.values()) else 0.10):
                if key.fd == 0:
                    data = os.read(0, 8192)
                    if not data:
                        return
                    incoming.extend(data)
                    if len(incoming) > MAX_INPUT:
                        incoming.clear()
                        emit('error', message='Control input is too long')
                    while b'\n' in incoming:
                        line, _, rest = incoming.partition(b'\n')
                        incoming[:] = rest
                        try:
                            command(json.loads(line))
                        except (ValueError, TypeError, OSError) as error:
                            emit('error', message=str(error))
                elif key.data is dsh:
                    # The next poll drains the pipe, including EOF and restart.
                    continue
                elif not isinstance(key.data, Session):
                    key.data.ready(key.fileobj, mask)
                elif len(outgoing) < 262144:
                    session = key.data
                    # A close request in the same select batch can unregister
                    # this PTY before its already-returned readiness is handled.
                    if session.closing or session.eof or session.fd != key.fd:
                        continue
                    try:
                        data = os.read(key.fd, 8192)
                    except OSError as error:
                        if error.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                            continue
                        if error.errno != errno.EIO:
                            raise
                        data = b''
                    if data:
                        emit('output', session.id, data=base64.b64encode(data).decode())
                    else:
                        remove_fd(session)
                        session.eof = True
    finally:
        if relays is not None:
            relays.sync([])
        dsh.close()
        for session in sessions.values():
            session.close()
        selector.close()


if __name__ == '__main__':
    main()
