#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the linked SLiRP provider without opening the guest disk."""
import ctypes as c
import socket
import sys
import time


def check(net):
    mac = c.create_string_buffer(6)
    mtu = c.c_uint()
    pairs = (c.c_uint16 * 34)()

    def update(host=0, guest=0, error=0):
        count = net.dsh_tcp_ports(host, guest, pairs, len(pairs))
        if error:
            assert count == error, count
            return
        assert 0 <= count <= len(pairs) and count % 2 == 0, count
        return dict(zip(pairs[:count:2], pairs[1:count:2]))

    update(error=-1)
    with socket.socket() as conflict:
        conflict.bind(('127.0.0.1', 8080))
        conflict.listen()
        assert net.darwin_uml_net_open(mac, c.byref(mtu)) == 0
        assert update() == {}
        update(8080, 8080, error=-2)
    assert update(8080, 8080) == {8080: 8080}
    for host, guest in [(80, 8081), (3000, 8080), (8080, 0), (8080, 3000), (0, 80), (65536, 1)]:
        update(host, guest, error=-5)

    with socket.socket() as reserved:
        reserved.bind(('127.0.0.1', 0))
        host = reserved.getsockname()[1]
        reserved.listen()
        update(host, 5173, error=-2)
    assert update(host, 5173) == update(host, 5173) == {8080: 8080, host: 5173}
    update(host, 3000, error=-2)
    assert update(host, 0) == {8080: 8080}
    with socket.socket() as probe:
        assert probe.connect_ex(('127.0.0.1', host)) != 0
    assert update(host, 5173)[host] == 5173

    # A synthetic guest requests the gateway's hardware address. Check that
    # a real host connection then reaches the mapped guest IP and TCP port.
    ip = socket.inet_aton('10.0.2.15')
    arp = (b'\xff' * 6 + mac.raw + bytes.fromhex('0806 0001 0800 06 04 0001') +
           mac.raw + ip + bytes(6) + socket.inet_aton('10.0.2.2')).ljust(60, b'\0')
    assert net.darwin_uml_net_write(arp, len(arp)) == 0
    buf = c.create_string_buffer(2048)
    with socket.create_connection(('127.0.0.1', host), timeout=2):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            net.harmosail_net_poll()
            n = net.darwin_uml_net_read(buf, len(buf))
            if n < 54 or buf.raw[12:14] != b'\x08\x00' or buf.raw[23] != 6:
                time.sleep(.005)
                continue
            assert buf.raw[:6] == mac.raw and buf.raw[30:34] == ip
            tcp = 14 + (buf.raw[14] & 15) * 4
            assert int.from_bytes(buf.raw[tcp+2:tcp+4], 'big') == 5173 and buf.raw[tcp+13] & 2
            break
        else:
            raise AssertionError('No forwarded guest TCP connection')
    net.harmosail_net_close()
    update(error=-1)
    assert net.darwin_uml_net_open(mac, c.byref(mtu)) == 0
    assert update() == {8080: 8080}
    net.harmosail_net_close()


if __name__ == '__main__':
    check(c.CDLL(sys.argv[1]))
    print('Loopback listeners, conflict recovery and guest TCP destination verified')
