# From inzoddwetrust/primer-panel@a8e18fe: backend/app/core/ratelimit.py
"""Limits of requests: so many of one address in a window, counted in Redis.

``INCR``, ``EXPIRE NX`` and nothing between them, in one transaction: a count
without a term would limit an address for ever. The window begins with its first
request and is not moved by the next ones.

An address is counted when it is a public one, IPv6 by its ``/64``: a subscriber
has all of it. Any other is the server's own network showing through, one for
everybody: it is passed, for a limit on it would close the door to all.

Redis down is ``RedisError``: the caller refuses.
"""

import ipaddress

from fastapi import Request
from redis.asyncio import Redis

from app.core.client_ip import client_ip


async def over_limit(
    request: Request, redis: Redis, bucket: str, limit: int, window_s: int
) -> bool:
    """Count this request in ``bucket``; is its address past ``limit``."""
    address = client_ip(request)
    if address is None or not address.is_global:
        return False
    source = str(address)
    if address.version == 6:
        source = str(ipaddress.ip_network((address, 64), strict=False))
    key = f"limit:{bucket}:{source}"
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incr(key)
        pipe.expire(key, window_s, nx=True)
        count, _ = await pipe.execute()
    return int(count) > limit
