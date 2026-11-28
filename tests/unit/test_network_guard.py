import socket

import pytest


def test_network_guard_external_host_raises():
    with socket.socket() as sock, pytest.raises(RuntimeError, match="external host"):
        sock.connect(("93.184.216.34", 443))
