# From inzoddwetrust/primer-panel@a8e18fe: backend/app/core/client_ip.py
"""The client's address, for the limits.

It is ``X-Real-IP`` -- the machine's nginx writes there the address it accepted
the connection from, over whatever the client sent -- and only when the peer is
that nginx: a private address, on the network of the server. Any other peer is
the client itself. ``X-Forwarded-For`` is never read: its first place is the
sender's word. uvicorn must leave the peer as it is (``--no-proxy-headers``,
backend/Dockerfile).
"""

import ipaddress

from fastapi import Request

Address = ipaddress.IPv4Address | ipaddress.IPv6Address


def _address(value: str) -> Address | None:
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def client_ip(request: Request) -> Address | None:
    """The address by the rule above; ``None`` when there is none to name."""
    peer = _address(request.client.host) if request.client else None
    if peer is None or not peer.is_private:
        return peer
    given = request.headers.getlist("x-real-ip")
    return (_address(given[0]) if len(given) == 1 else None) or peer
