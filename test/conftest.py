"""Shared test configuration.

Tests not marked ``network`` must stay offline: any attempt to open a
connection to a remote host fails loudly, so a test that silently started
depending on a live service is caught.
"""

import socket

import pytest

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", None}


@pytest.fixture(autouse=True)
def _block_network(request, monkeypatch):
    if request.node.get_closest_marker("network"):
        return

    real_getaddrinfo = socket.getaddrinfo

    def guarded_getaddrinfo(host, *args, **kwargs):
        if host not in _LOCAL_HOSTS:
            raise RuntimeError(
                f"Test hors ligne : accès réseau vers {host!r} interdit. "
                "Simuler la réponse, ou marquer le test @pytest.mark.network."
            )
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
