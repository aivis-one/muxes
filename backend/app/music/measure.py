"""The measure of a track, by ``ffmpeg``: how loud it is, where its sound begins and
ends, how long it is.

The thought of it is of the show (``analyse`` of aivis-one/DJMUXES@822ef83:
server/library.py), and so are its numbers: silence is under -50 dB for 0.3 s, -70
LUFS is the floor of the meter, less than five seconds of sound is no track. Two
things are not as there: the length is that of the decoded sound, for what a file
says of itself is a claim; and the text ``ffmpeg`` writes is not believed whole.

WHAT IS READ. ``ffmpeg`` prints the tags of the file too, and a title may look like
a line of a filter. Tags are printed before the line ``Output #0``, which begins with
no space and is written again and again by nobody but ``ffmpeg``: what came before
the last of them is thrown away, and the output is told to have no tags. The text is
never written to the log: it is somebody's.

``ffmpeg`` gets the file open, with no name and no other protocol, and is told its
kind, so it guesses nothing; it runs in ``cage.py``. It is the program in the package
``imageio-ffmpeg``, by the lock.
"""

import asyncio
import contextlib
import os
import re
import signal
import sys
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from importlib.util import find_spec
from pathlib import Path
from typing import BinaryIO

from app.music import cage
from app.music.kinds import AAC, FLAC, M4A, MP3, OGG, WAV, NoMusic, kind_of

SHORTEST_S = 5
LONGEST_S = 24 * 3600
FLOOR_LUFS = -70

# The names ffmpeg has for the kinds.
FORMATS = {MP3: "mp3", AAC: "aac", FLAC: "flac", WAV: "wav", OGG: "ogg", M4A: "mov"}

_FILTERS = "silencedetect=noise=-50dB:d=0.3,ebur128=framelog=quiet"
_OUTPUT = b"Output #0, null, to "
_SILENCE = re.compile(
    rb"\[Parsed_silencedetect_0 @ 0x[0-9a-f]+\] silence_(start|end): (-?[\d.]+)"
)
_LOUDNESS = re.compile(rb"    I: +(-?[\d.]+) LUFS")
_LENGTH = re.compile(rb"out_time_us=(\d+)")
_LINE_LONGEST = 4096
_PIECE = 2**16


class Verdict(StrEnum):
    """What a track is, once measured."""

    OK = "ok"
    UNPLAYABLE = "unplayable"
    SILENT = "silent"
    SHORT = "short"
    LOST = "lost"  # the storage has no such file


@dataclass(frozen=True)
class Sound:
    """The measure of a good track; ``starts`` and ``ends`` are of its sound, in
    seconds from the beginning."""

    seconds: float
    loudness: float
    starts: float
    ends: float


class RefusedError(Exception):
    """``ffmpeg`` cannot play the file, or not in the time it has."""


class NoCageError(Exception):
    """There is no way to run ``ffmpeg`` shut in: nothing is measured."""

    log_text = True


@dataclass
class _Heard:
    """What the lines said, as they come. Of silences only the ends of the track
    matter: a file may have a hundred thousand of them."""

    loudness: float | None = None
    seconds: float | None = None
    lead: float | None = None  # the silence it begins with, to its end
    leads: bool = False  # it began with one
    last: float | None = None  # the beginning of the last silence
    last_ends: float | None = None
    any_silence: bool = False

    def _forget(self) -> None:
        self.loudness = self.lead = self.last = self.last_ends = None
        self.leads = self.any_silence = False

    def err(self, line: bytes) -> None:
        if line.startswith(_OUTPUT):
            self._forget()
        elif found := _SILENCE.match(line):
            at = float(found[2])
            if found[1] == b"start":
                self.leads = self.leads or (not self.any_silence and at <= 0.05)
                self.last, self.last_ends, self.any_silence = at, None, True
            else:
                if self.leads and self.lead is None:
                    self.lead = at
                self.last_ends = at
        elif found := _LOUDNESS.fullmatch(line):
            self.loudness = float(found[1])

    def out(self, line: bytes) -> None:
        if found := _LENGTH.fullmatch(line):
            self.seconds = int(found[1]) / 1e6

    def judged(self) -> Sound | Verdict:
        seconds, loudness = self.seconds, self.loudness
        if seconds is None or loudness is None or not 0 < seconds <= LONGEST_S:
            raise RefusedError
        if seconds < SHORTEST_S:  # the meter hears nothing under 0.4 s
            return Verdict.SHORT
        starts = 0.0
        if self.leads:
            starts = seconds if self.lead is None else self.lead
        ends = seconds
        if self.last is not None and (
            self.last_ends is None or self.last_ends >= seconds - 0.1
        ):
            ends = min(seconds, self.last)
        if loudness <= FLOOR_LUFS or ends <= starts:
            return Verdict.SILENT
        sound = Sound(
            seconds=round(seconds, 3),
            loudness=loudness,
            starts=round(starts, 3),
            ends=round(ends, 3),
        )
        return Verdict.SHORT if sound.ends - sound.starts < SHORTEST_S else sound


def ffmpeg() -> str:
    """The program of the package, and no other that may be on the way."""
    found = find_spec("imageio_ffmpeg")
    if found is None or found.origin is None:
        raise NoCageError("there is no package imageio-ffmpeg")
    programs = list((Path(found.origin).parent / "binaries").glob("ffmpeg-*"))
    if len(programs) != 1:
        raise NoCageError("the package imageio-ffmpeg has no one ffmpeg")
    return str(programs[0])


async def _lines(stream: asyncio.StreamReader, take: Callable[[bytes], None]) -> None:
    """Every line of ``stream`` as it comes; one too long loses its beginning, and
    is marked so that it matches nothing."""
    left = b""
    while piece := await stream.read(_PIECE):
        *whole, left = (left + piece).split(b"\n")
        for line in whole:
            take(line)
        if len(left) > _LINE_LONGEST:
            left = b"?"
    take(left)


def caged(*command: str) -> tuple[str, ...]:
    """``command`` as it is run in the cage."""
    return (sys.executable, "-I", "-S", str(cage.__file__), str(os.getpid()), *command)


def reading(kind: str, fd: int) -> tuple[str, ...]:
    """``ffmpeg`` with the open file ``fd`` of ``kind`` for its input."""
    return (
        *(ffmpeg(), "-hide_banner", "-nostdin", "-nostats", "-threads", "1"),
        *("-protocol_whitelist", "fd", "-f", FORMATS[kind], "-fd", str(fd)),
        *("-i", "fd:", "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1"),
    )


def from_its_beginning(file: BinaryIO) -> int:
    """The descriptor of ``file``, all of it written down. ffmpeg reads on from where
    the descriptor stands, and ``file.seek`` may only move inside the buffer of
    Python."""
    file.flush()
    fd = file.fileno()
    os.lseek(fd, 0, os.SEEK_SET)
    return fd


async def _caged(*command: str, fd: int | None, heard: _Heard) -> int:
    """The code ``command`` ends with, in the cage. However this ends -- cancelled,
    out of time -- its whole group is killed and waited for."""
    process = await asyncio.create_subprocess_exec(
        *caged(*command),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={},
        pass_fds=() if fd is None else (fd,),
        start_new_session=True,
    )
    if process.stdout is None or process.stderr is None:
        raise TypeError("a process with no pipes")
    try:
        await asyncio.gather(
            _lines(process.stdout, heard.out), _lines(process.stderr, heard.err)
        )
        return await process.wait()
    finally:
        with contextlib.suppress(ProcessLookupError):  # all of it is over
            os.killpg(process.pid, signal.SIGKILL)
        await process.wait()


@dataclass
class _Said(_Heard):
    """The words of the cage about itself. They are the product's own when it runs no
    program, and only then they are read."""

    layer: str = ""

    def err(self, line: bytes) -> None:
        text = line.decode(errors="replace")
        if text.startswith(cage.SAYS):
            self.layer = text.removeprefix(cage.SAYS)


async def check_cage() -> None:
    """The cage holds here, or ``NoCageError`` with the name of the layer that does
    not."""
    ffmpeg()
    said = _Said()
    if (code := await _caged("check", fd=None, heard=said)) != 0:
        raise NoCageError(
            f"the cage of ffmpeg does not hold: {said.layer or f'code {code}'}"
        )


async def measure(file: BinaryIO, within: float) -> Sound | Verdict:
    """The measure of the track in ``file``, a file of the system, in ``within``
    seconds."""
    kind = await asyncio.to_thread(kind_of, file)
    if isinstance(kind, NoMusic):
        raise RefusedError
    fd = from_its_beginning(file)
    heard = _Heard()
    command = (
        *reading(kind, fd),
        *("-af", _FILTERS, "-t", str(LONGEST_S + 1), "-progress", "pipe:1"),
        *("-f", "null", "-"),
    )
    try:
        async with asyncio.timeout(within):
            code = await _caged(*command, fd=fd, heard=heard)
    except TimeoutError:
        raise RefusedError from None
    if code == cage.NO_CAGE:
        raise NoCageError("the cage of ffmpeg does not hold")
    if code != 0:
        raise RefusedError
    return heard.judged()
