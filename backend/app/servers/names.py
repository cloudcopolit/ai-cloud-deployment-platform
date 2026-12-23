"""Names on the internet: whether a domain leads to a server, and opening an address a customer
gave us without being led into our own network."""

from __future__ import annotations

import ipaddress
import socket

import httpx


def addresses_of(host: str) -> set[str]:
    try:
        return {str(info[4][0]) for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except OSError:
        return set()


def leads_to(name: str, address: str) -> bool:
    return address in addresses_of(name)


def is_public(address: str | None) -> bool:
    try:
        return ipaddress.ip_address(address or "").is_global
    except ValueError:
        return False


class PublicOnly(httpx.BaseTransport):
    """Connects to public addresses only. The name is looked up once and the connection goes to
    that address, so it cannot turn into another one between the check and the request."""

    def __init__(self, inner: httpx.BaseTransport | None = None) -> None:
        self._inner = inner or httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        found = sorted(addresses_of(host))
        if not found:
            raise httpx.ConnectError(f"{host} has no address", request=request)
        if not all(map(is_public, found)):
            raise httpx.ConnectError(f"{host} is not a public address", request=request)
        # the Host header is set already; the certificate has to be for the name
        request.extensions = {**request.extensions, "sni_hostname": host}
        request.url = request.url.copy_with(host=found[0])
        return self._inner.handle_request(request)

    def close(self) -> None:
        self._inner.close()
