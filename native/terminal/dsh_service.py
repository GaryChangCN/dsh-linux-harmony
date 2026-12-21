# SPDX-License-Identifier: GPL-2.0-only
"""Run inside the Linux serial broker. Never send stdout or stderr to the UI."""
import base64
import os
import json
import re
import signal
import stat
import subprocess
import time
from pathlib import Path

PUBLIC = 'http://127.0.0.1:8080'
COMMAND = [os.environ.get('HS_DSH_LAUNCHER', 'dsh'), 'web', '--no-open', '--host', '10.0.2.15', '--port', '8080',
           '--public-url', PUBLIC, '--trusted-host', '127.0.0.1:8080']
MAX_FILE = 32 * 1024 * 1024
CHUNK = 12288
PAGE = 128
MAX_ENTRIES = 8192


def valid_leaf(name):
    return (isinstance(name, str) and name not in ('', '.', '..') and '/' not in name
            and '\x00' not in name and not name.startswith('.upload-') and name.isprintable())


def open_folder(path):
    # A guest absolute path, never a host path or a shell expression. Pin each
    # directory before looking up the next component, including for uploads.
    if not isinstance(path, str) or not path.startswith('/') or len(path.encode()) > 4095:
        raise ValueError
    parts = path[1:].split('/') if path != '/' else []
    if parts and parts[0] in ('proc', 'sys', 'dev'):
        raise PermissionError
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open('/', flags)
    try:
        for part in parts:
            if not valid_leaf(part):
                raise ValueError
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except Exception:
        os.close(fd)
        raise



class DshService:
    def __init__(self, emit, root=None):
        self.emit = emit
        self.documents = (root or Path.home()).resolve() / 'Documents'
        self.folder_fd = self.temp = self.listing = None
        self.root = self.documents / 'deepseek-harness' / 'default-workspace'
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.patch = None
        self.process = self.transfer = None
        self.stop_at = self.deadline = 0
        self.restart = False
        self.tail = b''
        self.url = ''
        self.reason = ''

    def status(self, phase, message=''):
        extra = {}
        if phase == 'ready':
            # Read before another process can reuse the kernel's PID counter slot.
            try:
                rows = Path('/proc/harmosail_aot').read_text().splitlines()[1:]
                extra['aotEntries'] = sum(int(fields[2]) for row in rows
                                          if (fields := row.split()) and fields[0] == str(self.process.pid))
                extra['aotTasks'] = len(rows)
            except (OSError, IndexError, ValueError):
                pass
        self.emit('dsh', phase=phase, message=message, url=self.url,
                  reason=self.reason if phase == 'failed' else '', **extra)

    def start(self):
        if self.process:
            return
        self.reason = ''
        try:
            # The isolated checkpoint relay only forwards a verified URL.
            # Its restored server already has a workspace overlay from boot.py.
            if COMMAND[0] == '/opt/checkpoint/bridge.py':
                cmd = COMMAND[:1]
            else:
                import tempfile
                # The web profile picks Documents independently of cwd. Pass this
                # overlay before the first web flag, leaving the user profile intact.
                self.patch = tempfile.NamedTemporaryFile(mode='w', suffix='.yml')
                self.patch.write('- id: workspace-controller\n  config:\n    documentsDirectory: ' +
                                 json.dumps(str(self.documents)) + '\n')
                self.patch.write(Path(__file__).with_name('mobile.yml').read_text())
                self.patch.flush()
                cmd = COMMAND[:2] + ['--patch', self.patch.name] + COMMAND[2:]
            self.process = subprocess.Popen(cmd, cwd=self.root, stdin=subprocess.DEVNULL,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            start_new_session=True, env=dict(os.environ, NO_COLOR='1'))
            os.set_blocking(self.process.stdout.fileno(), False)
            # A Beta restore can fall back to one complete cold launch.
            beta = cmd[0] == '/opt/checkpoint/bridge.py' and os.path.isfile('/opt/checkpoint/beta')
            self.deadline = time.monotonic() + (420 if beta else 180)
            self.status('starting')
        except OSError as exc:
            self.reason = 'spawn_' + str(exc.errno)
            if self.patch:
                self.patch.close()
            self.status('failed', '无法启动 dsh，请在终端检查 dsh --version 和工作目录。')

    def stop(self, restart=False):
        self.restart = restart and self.process is not None
        self.url = ''
        if not self.process:
            if restart:
                self.start()
            else:
                self.status('stopped')
            return
        self.status('stopping')
        self.stop_at = time.monotonic() + 5
        self.kill(signal.SIGTERM)

    def kill(self, sig):
        try:
            os.killpg(self.process.pid, sig)
        except ProcessLookupError:
            pass

    def poll(self):
        proc = self.process
        if not proc:
            return
        if self.stop_at and time.monotonic() >= self.stop_at:
            self.kill(signal.SIGKILL)
        data = proc.stdout.read(16384)
        if data and not self.url and not self.stop_at:
            for tag in (b'EADDRNOTAVAIL', b'EADDRINUSE', b'EACCES', b'ENOENT', b'ENOMEM',
                        b'ERR_MODULE_NOT_FOUND', b'ERR_DLOPEN_FAILED', b'ENOSYS', b'EPERM',
                        b'not found', b'Permission denied', b'Fatal error', b'Out of memory'):
                if tag in data:
                    self.reason = tag.decode().replace(' ', '_')
            self.tail = (self.tail + data)[-32768:]
            lines = self.tail.split(b'\n')
            self.tail = lines.pop()
            for line in lines:
                clean = re.sub(rb'\x1b\[[0-9;]*[a-zA-Z]', b'', line)
                match = re.search(rb'http://127\.0\.0\.1:8080/\?token=[A-Za-z0-9_-]+(?=\s|$)', clean)
                if match:
                    self.url = match[0].decode('ascii', 'ignore')
                    self.status('ready')
                    self.tail = b''
                    break
        if not self.url and not self.stop_at and time.monotonic() >= self.deadline:
            self.stop()
            self.deadline = 0
        if proc.poll() is None:
            return
        if self.patch:
            self.patch.close()
        proc.stdout.close()
        self.process, self.url, self.tail = None, '', b''
        stopped, self.stop_at = self.stop_at, 0
        if self.restart:
            self.restart = False
            self.start()
        elif stopped and self.deadline:
            self.status('stopped')
        else:
            self.reason = ('timeout' if not self.deadline else 'exit_' + str(proc.returncode)) + '_' + self.reason
            self.status('failed', 'DSH 启动超时。' if not self.deadline else
                        'DSH 已退出。请检查 8080 端口和 dsh 安装状态。')

    def cancel(self):
        self.listing = None
        try:
            if self.transfer:
                self.transfer.close()
            if self.temp:
                try:
                    os.unlink(self.temp, dir_fd=self.folder_fd)
                except FileNotFoundError:
                    pass
        finally:
            if self.folder_fd is not None:
                os.close(self.folder_fd)
            self.temp = self.folder_fd = self.transfer = None

    def browse(self, v):
        self.cancel()
        fd = open_folder(v['path'])
        items = []
        self.truncated = False
        try:
            with os.scandir(fd) as entries:
                for entry in entries:
                    name = entry.name
                    if not valid_leaf(name) or (name.startswith('.') and not v.get('hidden')):
                        continue
                    if len(items) == MAX_ENTRIES:
                        self.truncated = True
                        break
                    if entry.is_dir(follow_symlinks=False):
                        kind = 'folder'
                    elif entry.is_file(follow_symlinks=False):
                        kind = 'file'
                    else:
                        kind = 'link' if entry.is_symlink() else 'special'
                    items.append(dict(name=name, kind=kind))
            writable = os.access('.', os.W_OK | os.X_OK, dir_fd=fd)
        finally:
            os.close(fd)
        self.listing = items
        self.index = 0
        return dict(self.next_page(0), writable=writable)

    def next_page(self, offset):
        if self.listing is None or self.index != offset:
            raise ValueError
        page = self.listing[offset:offset + PAGE]
        self.index += len(page)
        more = self.index < len(self.listing)
        if not more:
            self.listing = None
        return dict(entries=page, more=more, truncated=self.truncated)

    def begin_file(self, v):
        self.cancel()
        name = v['name']
        scoped = v['op'] in ('import_at', 'export_at')
        if not valid_leaf(name) or (not scoped and name.startswith('.')):
            raise ValueError
        self.folder_fd = fd = open_folder(v['path'] if scoped else str(self.root))
        self.offset = 0
        if v['op'] in ('import_at', 'import'):
            self.mode = 'import'
            self.size = v['size']
            if type(self.size) is not int or not 0 <= self.size <= MAX_FILE:
                raise ValueError
            try:
                os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise FileExistsError
            self.dest = name
            tmp = '.upload-' + os.urandom(16).hex()
            out = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=fd)
            self.temp = tmp
            self.transfer = os.fdopen(out, 'wb')
        else:
            self.mode = 'export'
            if not stat.S_ISREG(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                raise ValueError
            src = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            self.transfer = os.fdopen(src, 'rb')
            info = os.fstat(src)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
                raise ValueError
            self.size = info.st_size
        return dict(size=self.size)

    def file_op(self, v):
        op = v['op']
        if op == 'browse':
            return self.browse(v)
        if op == 'browse_next':
            return self.next_page(v['offset'])
        if op == 'list':
            files = []
            with os.scandir(self.root) as entries:
                for entry in entries:
                    if entry.name.startswith('.') or not entry.is_file(follow_symlinks=False):
                        continue
                    if len(files) == 200:
                        return dict(files=sorted(files), more=True)
                    files.append(entry.name)
            return dict(files=sorted(files))
        if op == 'cancel':
            self.cancel()
            return {}
        if op in ('import', 'export', 'import_at', 'export_at'):
            return self.begin_file(v)
        if not self.transfer or self.offset != v['offset']:
            raise ValueError
        if op == 'write_file' and self.mode == 'import':
            data = base64.b64decode(v['data'], validate=True)
            if len(data) > CHUNK or len(data) + self.offset > self.size:
                raise ValueError
            self.offset += self.transfer.write(data)
            if self.offset == self.size:
                self.transfer.close()
                os.link(self.temp, self.dest, src_dir_fd=self.folder_fd, dst_dir_fd=self.folder_fd,
                        follow_symlinks=False)
                self.cancel()
            return dict(offset=self.offset)
        if op == 'read_file' and self.mode == 'export':
            data = self.transfer.read(min(CHUNK, self.size - self.offset))
            self.offset += len(data)
            if self.offset == self.size:
                self.cancel()
            elif not data:
                raise ValueError
            return dict(offset=self.offset, data=base64.b64encode(data).decode())
        raise ValueError

    def request(self, v):
        if v['op'] == 'start_dsh':
            self.start()
        elif v['op'] in ('restart_dsh', 'stop_dsh'):
            self.stop(v['op'] == 'restart_dsh')
        else:
            try:
                result = self.file_op(v)
            except FileExistsError:
                self.cancel()
                result = dict(message='此目录已有同名文件，请改名后导入。')
            except PermissionError:
                self.cancel()
                result = dict(message='没有访问权限，或此系统目录不支持浏览。')
            except (FileNotFoundError, NotADirectoryError):
                self.cancel()
                result = dict(message='文件或目录已移动、不可用或为符号链接，请刷新。')
            except (KeyError, OSError, TypeError, ValueError):
                self.cancel()
                result = dict(message='无法读取此目录，请刷新或选择其他目录。' if v['op'] in ('browse', 'browse_next')
                              else '请检查目录权限、文件名和大小（最多 32 MiB）。')
            self.emit('file', seq=v.get('seq'), **result)

    def close(self):
        self.cancel()
        if self.process:
            self.kill(signal.SIGKILL)
            self.process.wait()
            self.process.stdout.close()
            if self.patch:
                self.patch.close()
