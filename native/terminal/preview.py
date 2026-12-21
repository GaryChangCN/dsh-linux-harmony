# SPDX-License-Identifier: GPL-2.0-only
"""Relay explicitly mapped IPv4 loopback servers to the guest end of SLiRP."""
import errno
import selectors
import socket

GUEST = '10.0.2.15'
READ = selectors.EVENT_READ
WRITE = selectors.EVENT_WRITE


def loopback_listeners():
    # Inspect listening addresses only. Never connect just to probe a service.
    with open('/proc/net/tcp') as table:
        return {int(fields[1][9:], 16) for row in table
                if len(fields := row.split()) > 3 and fields[3] == '0A'
                and fields[1].startswith('0100007F:')}


class PreviewRelays:
    """No threads or child processes in the PTY broker. Limit buffered data
    to one chunk per direction per connection, even for slow WebSocket clients.
    """
    def __init__(self, selector):
        self.selector = selector
        self.listeners = {}
        self.clients = set()

    def sync(self, ports):
        if not isinstance(ports, list) or len(ports) > 16 or any(
                type(p) is not int or not 1024 <= p <= 65535 or p == 8080 for p in ports):
            raise ValueError('Invalid preview ports')
        wanted = set(ports) & (loopback_listeners() if ports else set())
        for port in self.listeners.keys() - wanted:
            sock = self.listeners.pop(port)
            self.selector.unregister(sock)
            sock.close()
            for pair in list(self.clients):
                if pair.port == port:
                    pair.close()
        for port in wanted - self.listeners.keys():
            try:
                sock = socket.create_server((GUEST, port), backlog=32)
            except OSError as error:
                # A separate listener already serving the guest NIC wins.
                if error.errno == errno.EADDRINUSE:
                    continue
                raise
            sock.setblocking(False)
            self.listeners[port] = sock
            self.selector.register(sock, READ, self)

    def ready(self, listener, mask):
        if listener.fileno() < 0:
            return
        try:
            client, _ = listener.accept()
        except OSError:
            return
        if len(self.clients) >= 64:
            client.close()
            return
        try:
            pair = Connection(self, client, listener.getsockname()[1])
        except OSError:
            client.close()
            return
        self.clients.add(pair)


class Connection:
    def __init__(self, owner, client, port):
        self.owner = owner
        self.port = port
        client.setblocking(False)
        server = socket.socket()
        try:
            server.setblocking(False)
            result = server.connect_ex(('127.0.0.1', port))
            if result not in (0, errno.EINPROGRESS):
                raise OSError(result, 'Preview unavailable')
            self.peers = {client: server, server: client}
            self.pending = {client: b'', server: b''}
            self.eof = set()
            self.connecting = server
            self.owner.selector.register(server, WRITE, self)
        except OSError:
            server.close()
            raise

    def close(self):
        self.owner.clients.discard(self)
        for sock in self.peers:
            self.watch(sock, 0)
            sock.close()

    def watch(self, sock, mask):
        try:
            self.owner.selector.unregister(sock)
        except KeyError:
            pass
        if mask:
            self.owner.selector.register(sock, mask, self)

    def ready(self, sock, mask):
        if self not in self.owner.clients:
            return
        other = self.peers[sock]
        try:
            if self.connecting:
                if sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
                    return self.close()
                self.connecting = None
            elif mask & WRITE and self.pending[sock]:
                sent = sock.send(self.pending[sock])
                self.pending[sock] = self.pending[sock][sent:]
            elif mask & READ and not self.pending[other] and sock not in self.eof:
                self.pending[other] = sock.recv(65536)
                if not self.pending[other]:
                    self.eof.add(sock)
                    other.shutdown(socket.SHUT_WR)
            if len(self.eof) == 2:
                return self.close()
            for source, dest in self.peers.items():
                events = WRITE if self.pending[source] else 0
                if not self.pending[dest] and source not in self.eof:
                    events |= READ
                self.watch(source, events)
        except BlockingIOError:
            pass
        except OSError:
            self.close()
