# SPDX-License-Identifier: GPL-2.0-only
import base64
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'native/terminal'))
import dsh_service as service


class Runtime(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.events = []
        self.dsh = service.DshService(lambda kind, **kw: self.events.append(kw), self.home)
        self.addCleanup(self.dsh.close)

    def cmd(self, op, **kw):
        self.dsh.request(dict(op=op, seq=1, **kw))
        return self.events[-1]

    def test_transfer(self):
        for name, payload in [('空.txt', b''), ('数据 ①.bin', os.urandom(25300))]:
            self.cmd('import', name=name, size=len(payload))
            for i in range(0, max(1, len(payload)), service.CHUNK):
                block = payload[i:i+service.CHUNK]
                result = self.cmd('write_file', offset=i, data=base64.b64encode(block).decode())
                self.assertEqual(result['offset'], i+len(block))
            self.assertIn(name, self.cmd('list')['files'])
            self.assertIn('message', self.cmd('import', name=name, size=1))
            self.assertEqual(self.cmd('export', name=name)['size'], len(payload))
            data = bytearray()
            while self.dsh.transfer:
                data.extend(base64.b64decode(self.cmd('read_file', offset=len(data))['data']))
            self.assertEqual(data, payload)

    def test_preview_releases_transfer_for_export(self):
        name = 'preview.txt'
        payload = b'x' * (service.CHUNK - 1) + '示例'.encode()
        (self.dsh.root / name).write_bytes(payload)
        self.assertEqual(self.cmd('export', name=name)['size'], len(payload))
        first = self.cmd('read_file', offset=0)
        self.assertEqual(first['offset'], service.CHUNK)
        self.assertEqual(base64.b64decode(first['data']), payload[:service.CHUNK])
        self.cmd('cancel')
        self.assertIsNone(self.dsh.transfer)
        self.assertEqual(self.cmd('export', name=name)['size'], len(payload))
        self.assertEqual(self.cmd('read_file', offset=0)['data'], first['data'])
        self.assertEqual(self.cmd('read_file', offset=service.CHUNK)['offset'], len(payload))
        self.assertEqual((self.dsh.root / name).read_bytes(), payload)

    def test_partial_and_unsafe_files(self):
        self.cmd('import', name='x', size=10)
        self.assertIn('message', self.cmd('write_file', offset=1, data='YQ=='))
        self.assertFalse(list(self.dsh.root.iterdir()))
        for name in ('../x', '/tmp/a', '.env', 'sub/file'):
            self.assertIn('message', self.cmd('import', name=name, size=1))
        self.assertIn('message', self.cmd('import', name='x', size=service.MAX_FILE+1))
        (self.dsh.root/'link').symlink_to(ROOT/'LICENSE')
        self.assertIn('message', self.cmd('export', name='link'))
        self.assertEqual(self.cmd('list')['files'], [])

    def test_browse_paged_snapshot_and_hidden(self):
        folder = self.dsh.root / '项目 #1'
        folder.mkdir()
        (folder / '.hidden').mkdir()
        for i in range(300):
            (folder / str(i)).touch()
        page = self.cmd('browse', path=str(folder))
        self.assertTrue(page['writable'])
        names = list(page['entries'])
        (folder / 'later').touch()
        while page['more']:
            page = self.cmd('browse_next', offset=len(names))
            names.extend(page['entries'])
        self.assertEqual(sorted(entry['name'] for entry in names), sorted(map(str, range(300))))
        self.assertIsNone(self.dsh.listing)
        self.assertIn('message', self.cmd('browse_next', offset=300))
        page = self.cmd('browse', path=str(folder), hidden=True)
        names = list(page['entries'])
        while page['more']:
            page = self.cmd('browse_next', offset=len(names))
            names.extend(page['entries'])
        self.assertIn(dict(name='.hidden', kind='folder'), names)
        self.assertIn(dict(name='later', kind='file'), names)
        self.assertIn(dict(name='项目 #1', kind='folder'),
                      self.cmd('browse', path=str(self.dsh.root))['entries'])

    def test_scoped_transfer_survives_parent_rename(self):
        folder = self.dsh.documents / 'other'
        folder.mkdir()
        name = '示例.txt'
        payload = base64.b64encode(b'hello').decode()
        self.assertEqual(self.cmd('import_at', path=str(folder), name=name, size=5)['size'], 5)
        moved = folder.rename(self.dsh.documents / 'moved')
        folder.mkdir()
        self.assertEqual(self.cmd('write_file', offset=0, data=payload)['offset'], 5)
        self.assertFalse((folder / name).exists())
        self.assertFalse((self.dsh.root / name).exists())
        self.assertEqual(self.cmd('export_at', path=str(moved), name=name)['size'], 5)
        self.assertEqual(self.cmd('read_file', offset=0)['data'], payload)
        self.assertIn('message', self.cmd('import_at', path=str(moved), name=name, size=5))
        self.assertIsNone(self.dsh.folder_fd)
        self.cmd('import_at', path=str(folder), name='tmp', size=5)
        self.cmd('cancel')
        self.assertFalse(list(folder.iterdir()))

    def test_browse_rejects_links_special_files_and_bad_paths(self):
        folder = self.dsh.root
        (folder / 'jump').symlink_to(self.dsh.documents)
        os.mkfifo(folder / 'pipe')
        entries = self.cmd('browse', path=str(folder))['entries']
        self.assertIn(dict(name='jump', kind='link'), entries)
        self.assertIn(dict(name='pipe', kind='special'), entries)
        for path in ('', 'relative', '/proc', '/sys', '/dev', '/dev/fd', '//proc', '/./proc',
                     str(folder) + '/..', str(folder / 'jump'), str(folder / 'jump' / 'deepseek-harness')):
            self.assertIn('message', self.cmd('browse', path=path))
            self.assertIn('message', self.cmd('import_at', path=path, name='blocked', size=1))
        for name in ('jump', 'pipe', 'x/y', '..', '.', 'a\nb', '.upload-temp'):
            self.assertIn('message', self.cmd('export_at', path=str(folder), name=name))
        self.assertIsNone(self.dsh.folder_fd)

    def test_ready_counts_only_launched_process(self):
        child = unittest.mock.Mock(pid=17)
        self.dsh.process = child
        try:
            header = 'pid mm_generation native_entries\n'
            with patch.object(Path, 'read_text', return_value=header+'117 9 999\n17 4 173\n'):
                self.dsh.status('ready')
            self.assertEqual(self.events[-1]['aotEntries'], 173)
            with patch.object(Path, 'read_text', return_value=header+'117 9 999\n'):
                self.dsh.status('ready')
            self.assertEqual(self.events[-1]['aotEntries'], 0)
            with patch.object(Path, 'read_text', side_effect=FileNotFoundError):
                self.dsh.status('ready')
            self.assertNotIn('aotEntries', self.events[-1])
        finally:
            self.dsh.process = None

    def test_checkpoint_relay_needs_no_workspace_patch(self):
        relay = '/opt/checkpoint/bridge.py'
        popen = subprocess.Popen
        def launch(cmd, **kwargs):
            self.assertEqual(cmd, [relay])
            return popen(['/bin/sh', '-c', 'exit 1'], **kwargs)
        with patch.object(service, 'COMMAND', [relay, 'web']), \
                patch.object(service.subprocess, 'Popen', side_effect=launch):
            self.dsh.start()
            self.assertIsNone(self.dsh.patch)
            self.dsh.process.wait(timeout=3)
            self.dsh.poll()
            self.assertEqual(self.events[-1]['phase'], 'failed')
            self.dsh.start()
            self.dsh.close()
            self.dsh.process = None

    def test_diagnostic_does_not_export_child_output(self):
        # Synthetic failure with a private-looking URL. Only a known category can leave the guest.
        binary = self.home/'broken.sh'
        binary.write_text('echo "ENOENT https://invalid.local/?token=never-emit"; exit 7')
        with patch.object(service, 'COMMAND', ['/bin/sh', str(binary)]):
            self.dsh.start()
            self.dsh.process.wait(timeout=3)
            self.dsh.poll()
        self.assertEqual(self.events[-1]['reason'], 'exit_7_ENOENT')
        self.assertNotIn('never-emit', json.dumps(self.events))

    def test_broker_follows_replaced_web_pipe(self):
        binary = self.home/'dsh'
        binary.write_text('#!/bin/sh\necho "http://127.0.0.1:8080/?token=mock-$$"\nexec sleep 60\n')
        binary.chmod(0o755)
        launcher = ROOT/'native/terminal/session_agent.py'
        # The init system may not pass /usr/local/bin to the user session.
        env = dict(HOME=str(self.home), PATH='/bin:/usr/bin', SHELL='/bin/sh',
                   HS_DSH_LAUNCHER=str(binary))
        with subprocess.Popen([sys.executable, '-S', '-B', '-u', launcher], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, bufsize=0, cwd=self.home, env=env) as proc:
            def receive():
                self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
                line = proc.stdout.readline()
                self.assertTrue(line.startswith(b'\x1eHS1 '))
                return json.loads(line[5:])

            def request(op, phases):
                proc.stdin.write(json.dumps(dict(id='dsh', op=op)).encode()+b'\n')
                for phase in phases:
                    event = receive()
                    self.assertEqual(event['phase'], phase)
                return event['url']

            try:
                self.assertEqual(receive()['kind'], 'ready')
                first = request('start_dsh', ['starting', 'ready'])
                second = request('restart_dsh', ['stopping', 'starting', 'ready'])
                self.assertNotEqual(first, second)
                self.assertFalse(request('stop_dsh', ['stopping', 'stopped']))
                self.assertTrue(request('start_dsh', ['starting', 'ready']))
            finally:
                proc.stdin.close()
                proc.wait(timeout=5)
            self.assertEqual(proc.returncode, 0)

    def test_guest_agent(self):
        with subprocess.Popen([sys.executable, '-u', ROOT/'native/terminal/session_agent.py'], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, bufsize=0, cwd=self.home,
                              env={'HOME': str(self.home), 'PATH': '/usr/bin:/bin', 'SHELL': '/bin/sh'}) as proc:
            def receive(timeout=5):
                self.assertTrue(select.select([proc.stdout], [], [], timeout)[0])
                row = proc.stdout.readline()
                self.assertTrue(row.startswith(b'\x1eHS1 '))
                return json.loads(row[5:])
            def send(req):
                proc.stdin.write(json.dumps(req).encode()+b'\n')
            def expect(ident, kind, text=b''):
                seen = b''
                # PTY echo can deliver a long command one character per event.
                # Bound the wait by time, independently of how reads are split.
                deadline = time.monotonic() + 5
                while (remaining := deadline - time.monotonic()) > 0:
                    event = receive(remaining)
                    self.assertNotEqual(event['kind'], 'error')
                    if event['id'] != ident or event['kind'] != kind:
                        continue
                    if kind == 'output':
                        seen += base64.b64decode(event['data'])
                    if text in seen:
                        return
                self.fail('Expected terminal event was not received')

            def shell(ident, line):
                send(dict(id=ident, op='write', data=base64.b64encode(line+b'\r').decode()))
            try:
                self.assertEqual(receive()['kind'], 'ready')
                if sys.platform.startswith('linux'):
                    send(dict(op='system_info'))
                    info = receive()['info']
                    self.assertEqual((info['kernel'], info['architecture']), (os.uname().release, os.uname().machine))
                send(dict(id='dsh', op='start_dsh'))
                error = receive()
                self.assertEqual(error['phase'], 'failed')
                self.assertEqual(error['reason'], 'spawn_2')
                send(dict(id='1', op='open'))
                self.assertEqual(receive()['kind'], 'opened')
                shell('1', b'pwd')
                expect('1', 'output', b'deepseek-harness/default-workspace')
                send(dict(id='2', op='open'))
                expect('2', 'opened')
                shell('1', b'export SESSION=left; echo 379 > result.txt; echo "$SESSION-done"')
                expect('1', 'output', b'left-done')
                shell('2', b'echo "${SESSION:-right}-$(cat result.txt)"')
                expect('2', 'output', b'right-379')
                send(dict(id='1', op='close'))
                expect('1', 'closed')
                shell('2', b'echo $((379+1))')
                expect('2', 'output', b'380')
            finally:
                proc.stdin.close()
                proc.wait(timeout=5)
            self.assertEqual(proc.returncode, 0)

    @unittest.skipUnless(os.getenv('DSH_TEST_BIN'), 'set DSH_TEST_BIN to run official dsh')
    def test_web_lifecycle(self):
        binary = str(Path(os.environ['DSH_TEST_BIN']).resolve())
        cmd = [binary if arg == 'dsh' else ('127.0.0.1' if arg == '10.0.2.15' else arg)
               for arg in service.COMMAND]
        def wait_ready():
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                self.dsh.poll()
                if self.dsh.url:
                    return self.dsh.url
                if not self.dsh.process:
                    break
                time.sleep(.05)
            self.fail('web service did not start')
        with patch.object(service, 'COMMAND', cmd), patch.dict(os.environ, {
                'HOME': str(self.home), 'PATH': os.environ['PATH'], 'DSH_HOME': str(self.home/'.dsh')}, clear=True):
            self.dsh.start()
            url = wait_ready()
            self.assertTrue(re.fullmatch(r'http://127\.0\.0\.1:8080/\?token=[\w-]+', url))
            with urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor()).open(url, timeout=10) as res:
                self.assertEqual(res.status, 200)
                self.assertNotIn('token=', res.geturl())
            self.dsh.stop(True)
            self.assertTrue(wait_ready() != url)
            self.dsh.stop()
            for _ in range(150):
                self.dsh.poll()
                if not self.dsh.process:
                    break
                time.sleep(.05)
            self.assertEqual(self.events[-1]['phase'], 'stopped')


if __name__ == '__main__':
    unittest.main()
