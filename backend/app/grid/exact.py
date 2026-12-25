"""A file the screen can seek in to the sample.

Chrome looks for a moment of a bare mp3 by guess. Measured in Chrome 159, against what
``ffmpeg`` decodes, for the grid is of that: a constant bitrate is off by up to 25 ms, a
variable one by up to 0.8 s, and with no header of its length by four seconds; an aac
with no index has a wrong length and no end. The same frames in an mp4, where each has
its place written down, are off by nothing. m4a, flac, wav and Opus are exact as they
are. (The thought is of aivis-one/DJMUXES@822ef83: server/library.py, ``repack``.)

KNOWN CEILING: Vorbis is mixed by the plain fade.
1. Mechanism: Chrome is 23 ms ahead after every seek in it, in Ogg, WebM and mp4 alike:
   it is the decoder, not the index.
2. Status: acknowledged by design.
3. Card: none -- MX-23 meets it as any track that is not ``exact``.
4. Trigger: hosts who bring ogg, and a show that fades them all.
5. Fix: a copy in flac, exact and several times larger.
6. Rejected: 23 ms taken off the grid -- seen in one file of one encoder."""

import asyncio
import os
import signal
from typing import BinaryIO

from app.music import cage
from app.music.kinds import AAC, M4A, MP3, OGG, is_opus, kind_of
from app.music.measure import (
    NoCageError,
    RefusedError,
    Sound,
    caged,
    from_its_beginning,
    measure,
    reading,
)

LARGEST = 60 * 2**20
"""Of the new file: the index of the longest mp3 is some megabytes."""

REPACKED = (MP3, AAC)

LENGTH_S = 0.1
"""So much may the lengths of the two differ."""


def is_exact(file: BinaryIO, kind: str) -> bool:
    return kind not in REPACKED and (kind != OGG or is_opus(file))


async def repack(source: BinaryIO, kind: str, target: BinaryIO, within: float) -> None:
    """The frames of ``source`` in an mp4, not one encoded anew. ``RefusedError`` -- it
    cannot be done."""
    fd = from_its_beginning(source)
    out = target.fileno()
    process = await asyncio.create_subprocess_exec(
        *caged(
            f"{cage.WRITES}{LARGEST}",
            *reading(kind, fd),
            *("-c", "copy", "-f", "mp4", "-fd", str(out), "fd:"),
        ),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
        env={},
        pass_fds=(fd, out),
        start_new_session=True,
    )
    try:
        async with asyncio.timeout(within):
            code = await process.wait()
    except TimeoutError:
        raise RefusedError from None
    finally:
        if process.returncode is None:
            os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
    if code == cage.NO_CAGE:
        raise NoCageError("the cage of ffmpeg does not hold")
    if code != 0 or await asyncio.to_thread(kind_of, target) != M4A:
        raise RefusedError
    os.lseek(out, 0, os.SEEK_SET)
    target.seek(0)


async def as_before(file: BinaryIO, seconds: float, within: float) -> Sound | None:
    """The measure of ``file``, if ``ffmpeg`` plays all of it and it is as long as the
    music was."""
    try:
        heard = await measure(file, within)
    except RefusedError:
        return None
    if isinstance(heard, Sound) and abs(heard.seconds - seconds) <= LENGTH_S:
        return heard
    return None
