import socket

import pytest


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def guarded(method):
        def local(sock, address):
            if address[0] not in ("127.0.0.1", "::1"):
                pytest.fail("Tick-Stream unit tests cannot use the network")
            return method(sock, address)
        return local
    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, guarded(getattr(socket.socket, name)))
