# SPDX-License-Identifier: GPL-2.0-only
"""Exercise guest loopback forwarding on a private, ephemeral test pair."""
import errno
import io
import os
from pathlib import Path
import selectors
import socket
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'native/terminal'))
import preview


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.selector = selectors.DefaultSelector()
        self.addCleanup(self.selector.close)
        self.relays = preview.PreviewRelays(self.selector)
        self.addCleanup(self.relays.sync, [])

    def tick(self):
        for key, mask in self.selector.select(1):
            key.data.ready(key.fileobj, mask)

    def test_filter_listening_addresses(self):
        data = '  sl local_address rem_address st\n'
        for i, (addr, state) in enumerate([('0100007F', '0A'), ('0100007F', '01'),
                                            ('00000000', '0A'), ('0F02000A', '0A')]):
            data += f'{i}: {addr}:{8732+i:04X} 00000000:0000 {state} rest\n'
        with patch('builtins.open', return_value=io.StringIO(data)):
            self.assertEqual(preview.loopback_listeners(), {8732})

    def test_no_implicit_or_reserved_ports(self):
        for ports in (None, [False], ['3000'], [8080], [20], [65536], [5173]*17):
            with self.assertRaises(ValueError):
                self.relays.sync(ports)
        with patch.object(preview, 'loopback_listeners', return_value={8732}), \
                patch.object(socket, 'create_server') as bind:
            self.relays.sync([5173])
            bind.assert_not_called()
            bind.side_effect = OSError(errno.EADDRINUSE, 'Direct listener')
            self.relays.sync([8732])
            bind.assert_called_once_with(('10.0.2.15', 8732), backlog=32)
        self.assertFalse(self.relays.listeners)

    def connect(self):
        # The Mac running the tests does not have the guest's 10.0.2.15.
        # Use an independent loopback port for the incoming side only.
        service = socket.create_server(('127.0.0.1', 0))
        self.addCleanup(service.close)
        service.settimeout(2)
        port = service.getsockname()[1]
        front = socket.create_server(('127.0.0.1', 0))
        self.addCleanup(front.close)
        with patch.object(preview, 'loopback_listeners', return_value={port}), \
                patch.object(socket, 'create_server', return_value=front) as bind:
            self.relays.sync([port, port])
            self.relays.sync([port])
            bind.assert_called_once_with(('10.0.2.15', port), backlog=32)
        client = socket.create_connection(front.getsockname(), 2)
        self.addCleanup(client.close)
        real = preview.Connection
        with patch.object(preview, 'Connection', side_effect=lambda owner, peer, _: real(owner, peer, port)):
            self.tick()
        origin, _ = service.accept()
        origin.settimeout(2)
        self.addCleanup(origin.close)
        self.tick()
        return client, origin

    def test_half_close_and_bidirectional_payload(self):
        client, origin = self.connect()
        client.sendall(b'GET / HTTP/1.0\r\n\r\n')
        client.shutdown(socket.SHUT_WR)
        for _ in range(3):
            self.tick()
        self.assertEqual(origin.recv(100), b'GET / HTTP/1.0\r\n\r\n')
        self.assertEqual(origin.recv(1), b'')
        payload = os.urandom(87000)
        origin.sendall(payload)
        origin.shutdown(socket.SHUT_WR)
        result = bytearray()
        client.setblocking(False)
        for _ in range(50):
            self.tick()
            try:
                result.extend(client.recv(131072))
            except BlockingIOError:
                pass
            if not self.relays.clients:
                break
        self.assertFalse(self.relays.clients)
        self.assertEqual(bytes(result), payload)

    def test_closing_mapping_releases_both_ends(self):
        client, origin = self.connect()
        self.relays.sync([])
        self.assertFalse(self.selector.get_map())
        self.assertFalse(self.relays.clients)
        self.assertEqual(client.recv(1), b'')
        self.assertEqual(origin.recv(1), b'')
