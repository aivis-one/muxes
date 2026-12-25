"""The letters, on their way to comms: its stream of events, in its own Redis.

In the order they were written, for comms is to know a guest before it writes to them. A
letter is deleted after it is in the stream: a process that dies between the two sends
it again, and comms takes the same one twice for one, by its key and by the version of a
person. comms deletes from the stream itself, and nothing is ever trimmed here.

A letter that waited past its time is not sent (``Letter.until``): an answer to a guest,
a question to a language model (``app/mc/host.py``)."""

import json
import logging

from redis.asyncio import Redis
from sqlalchemy import delete, func, select

from app.core.state import Stores
from app.guests.models import Letter

logger = logging.getLogger(__name__)

STREAM = "comms:events"
AT_ONCE = 100


async def post(stores: Stores, redis: Redis) -> bool:
    """Send what there is, so many at a time. ``False`` -- there was nothing."""
    async with stores.sessions() as session:
        found = (
            await session.execute(
                select(Letter, Letter.until <= func.now())
                .order_by(Letter.id)
                .limit(AT_ONCE)
            )
        ).all()
    if not found:
        return False
    late = 0
    for letter, is_late in found:
        if is_late:
            late += 1
            continue
        data = json.dumps(letter.data, ensure_ascii=False)
        await redis.xadd(STREAM, {"event": letter.event, "data": data})
    async with stores.sessions.begin() as session:
        numbers = [letter.id for letter, _ in found]
        await session.execute(delete(Letter).where(Letter.id.in_(numbers)))
    if late:
        logger.warning(
            "%s letters to comms are too late to send",
            late,
            extra={"event": "guests.late", "ctx": {"letters": late}},
        )
    return True
