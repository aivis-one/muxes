"""What a file is, by what is in it; its name and what the browser calls it are not
asked.

The kinds are those the screen plays (the show's own seven, two of them in Ogg). It
is the kind that is judged and not the sound: a file that begins well and is
broken further on passes here.

- **mp3**, **aac** -- three frames in a row, of one stream. A file that begins with
  an ID3 tag has them within the first 64 KB after it, for tags lie of their
  length. Any other has them at once, zeros aside: an archive with an mp3 in it,
  uncompressed, has frames near its beginning too;
- **flac**, **wav** -- the mark and the parameters of a sound;
- **ogg** -- every stream of it is Vorbis, Opus or FLAC, or the table of the others;
- **m4a** -- a track of sound in AAC and no track of a picture. ALAC is told
  apart: the person can do something about it.

A file is somebody's: every walk below has an end of its own, and nothing is read
by a length the file gives.
"""

import struct
from collections.abc import Iterator
from enum import StrEnum
from typing import BinaryIO

MP3 = "audio/mpeg"
AAC = "audio/aac"
FLAC = "audio/flac"
WAV = "audio/wav"
OGG = "audio/ogg"
M4A = "audio/mp4"


class NoMusic(StrEnum):
    """Why a file is not taken."""

    NOT_MUSIC = "not_music"
    ALAC = "alac"


WINDOW = 64 * 1024
FRAMES = 3
# The longest frame: ADTS keeps its length in 13 bits.
_FRAME_LONGEST = 2**13
_BOXES_MOST = 2000
_PAGES_MOST = 16

_RATES = ((11025, 12000, 8000), (), (22050, 24000, 16000), (44100, 48000, 32000))
_KBPS_1 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
_KBPS_2 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)


def _mp3_frame(head: bytes) -> tuple[int, int] | None:
    """The length of the frame of Layer III that begins with ``head``, and what
    every frame of its stream has alike."""
    if len(head) < 4 or head[0] != 0xFF or head[1] & 0xE6 != 0xE2:
        return None
    version, kbps, rate = (head[1] >> 3) & 3, head[2] >> 4, (head[2] >> 2) & 3
    if version == 1 or kbps in (0, 15) or rate == 3:
        return None
    table, samples = (_KBPS_1, 144) if version == 3 else (_KBPS_2, 72)
    length = samples * table[kbps] * 1000 // _RATES[version][rate]
    return length + ((head[2] >> 1) & 1), version << 2 | rate


def _adts_frame(head: bytes) -> tuple[int, int] | None:
    if len(head) < 7 or head[0] != 0xFF or head[1] & 0xF6 != 0xF0:
        return None
    rate = (head[2] >> 2) & 15
    length = (head[3] & 3) << 11 | head[4] << 3 | head[5] >> 5
    return (length, rate) if rate < 13 and length > 7 else None


def _framed(data: bytes, at: int) -> str | None:
    """The kind of ``FRAMES`` frames in a row at ``at``."""
    for kind, frame in ((MP3, _mp3_frame), (AAC, _adts_frame)):
        place, alike = at, None
        for _ in range(FRAMES):
            found = frame(data[place : place + 7])
            if found is None or alike not in (None, found[1]):
                break
            place, alike = place + found[0], found[1]
        else:
            if place <= len(data):
                return kind
    return None


def _frames(file: BinaryIO, start: int, tagged: bool) -> str | None:
    file.seek(start)
    data = file.read(WINDOW + FRAMES * _FRAME_LONGEST)
    if not tagged:
        return _framed(data, len(data) - len(data.lstrip(b"\0")))
    at = data.find(b"\xff")
    while 0 <= at < WINDOW:
        if (kind := _framed(data, at)) is not None:
            return kind
        at = data.find(b"\xff", at + 1)
    return None


def _after_id3(file: BinaryIO) -> int:
    """Where the tag at the beginning ends; 0 -- there is none."""
    file.seek(0)
    head = file.read(10)
    if len(head) < 10 or not head.startswith(b"ID3"):
        return 0
    a, b, c, d = (each & 0x7F for each in head[6:])
    footer = 10 if head[5] & 0x10 else 0
    return 10 + (a << 21 | b << 14 | c << 7 | d) + footer


def _flac(file: BinaryIO, start: int) -> bool:
    file.seek(start)
    head = file.read(42)
    if len(head) < 42 or head[4] & 0x7F or head[5:8] != b"\0\0\x22":
        return False
    return int.from_bytes(head[18:21], "big") >> 4 > 0  # the rate


def _wav(file: BinaryIO) -> bool:
    """PCM, float and the two laws of telephones; and a chunk of sound."""
    file.seek(12)
    sound = False
    for _ in range(_BOXES_MOST):
        head = file.read(8)
        if len(head) < 8:
            return False
        size = struct.unpack("<I", head[4:])[0]
        if head.startswith(b"data"):
            return sound and size > 0
        body = file.read(16) if head.startswith(b"fmt ") else b""
        if len(body) == 16:
            form, channels, rate = struct.unpack("<HHI", body[:8])
            sound = form in (1, 3, 6, 7, 0xFFFE) and channels > 0 and rate > 0
        file.seek(size + size % 2 - len(body), 1)
    return False


def _ogg(file: BinaryIO) -> bool:
    """The first pages, one of each stream, say what the streams are."""
    file.seek(0)
    sound = False
    for _ in range(_PAGES_MOST):
        head = file.read(27)
        if len(head) < 27 or not head.startswith(b"OggS\0") or not head[5] & 2:
            break
        body = file.read(sum(file.read(head[26])))
        if body.startswith((b"\x01vorbis", b"OpusHead", b"\x7fFLAC")):
            sound = True
        elif not body.startswith(b"fishead\0"):
            return False
    return sound


class _Boxes:
    """The boxes of an mp4, so many in all."""

    def __init__(self, file: BinaryIO) -> None:
        self._file = file
        self._left = _BOXES_MOST

    def of(self, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
        """The name, the beginning and the end of what is in each."""
        while start + 8 <= end and self._left > 0:
            self._left -= 1
            self._file.seek(start)
            head = self._file.read(16)
            if len(head) < 8:
                return
            size, inner = int.from_bytes(head[:4], "big"), start + 8
            if size == 1:
                size, inner = int.from_bytes(head[8:16], "big"), start + 16
            stop = end if size == 0 else start + size
            if stop < inner:
                return
            yield head[4:8], inner, min(stop, end)
            start = stop

    def one(self, path: tuple[bytes, ...], start: int, end: int) -> bytes:
        """The first bytes of the box at ``path``; none -- there is no such."""
        for name, inner, stop in self.of(start, end):
            if name == path[0]:
                if len(path) > 1:
                    return self.one(path[1:], inner, stop)
                self._file.seek(inner)
                return self._file.read(min(16, stop - inner))
        return b""


def is_opus(file: BinaryIO) -> bool:
    """Is it Opus alone, of what an ``OGG`` may be."""
    file.seek(0)
    head = file.read(27)
    first = file.read(sum(file.read(head[26]))) if len(head) == 27 else b""
    return first.startswith(b"OpusHead")


def _m4a(file: BinaryIO) -> str | NoMusic:
    boxes = _Boxes(file)
    codecs = []
    for name, start, end in boxes.of(0, file.seek(0, 2)):
        if name != b"moov":
            continue
        for inner, begins, stops in boxes.of(start, end):
            if inner != b"trak":
                continue
            what = boxes.one((b"mdia", b"hdlr"), begins, stops)[8:12]
            if what == b"vide":
                return NoMusic.NOT_MUSIC
            if what == b"soun":
                path = (b"mdia", b"minf", b"stbl", b"stsd")
                codecs.append(boxes.one(path, begins, stops)[12:16])
    if codecs and set(codecs) == {b"mp4a"}:
        return M4A
    return NoMusic.ALAC if b"alac" in codecs else NoMusic.NOT_MUSIC


def kind_of(file: BinaryIO) -> str | NoMusic:
    """The media type of the music in ``file``, or why it is not taken."""
    file.seek(0)
    head = file.read(12)
    if head[4:8] == b"ftyp":
        return _m4a(file)
    if head.startswith(b"OggS"):
        return OGG if _ogg(file) else NoMusic.NOT_MUSIC
    if head.startswith(b"RIFF") and head.endswith(b"WAVE"):
        return WAV if _wav(file) else NoMusic.NOT_MUSIC
    start = _after_id3(file)
    file.seek(start)
    if file.read(4) == b"fLaC":
        return FLAC if _flac(file, start) else NoMusic.NOT_MUSIC
    return _frames(file, start, tagged=start > 0) or NoMusic.NOT_MUSIC
