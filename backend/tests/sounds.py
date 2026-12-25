"""Music of the tests, made byte by byte: nobody's music is in the repository, and
CI has no encoder. Each is of its kind by the form; what it sounds like is silence.

``salt`` makes a file unlike another of its kind; ``tags`` are its title and artist.
"""

import random
import struct

FRAME = b"\xff\xfb\x90\x00" + bytes(413)
"""MPEG 1, Layer III, 128 kbit/s, 44100 Hz: 417 bytes, 1152 samples."""

NOISE = FRAME * 3 + random.Random(8).randbytes(200_000)  # noqa: S311 -- no secret
"""It begins as a track, and no more of it plays."""

Tags = tuple[str, str]


def id3(*frames: tuple[bytes, bytes]) -> bytes:
    """A tag ID3v2.3 of ``frames``."""
    body = b"".join(
        name + struct.pack(">I", len(data)) + b"\0\0" + data for name, data in frames
    )
    size = bytes(len(body) >> shift & 0x7F for shift in (21, 14, 7, 0))
    return b"ID3\x03\0\0" + size + body


def text(value: str) -> bytes:
    return b"\1" + value.encode("utf-16")


def mp3(salt: str = "", tags: Tags | None = None, frames: int = 1000) -> bytes:
    """``frames`` * 1152 / 44100 seconds; a thousand is 26.12."""
    said = [(b"TXXX", b"\0salt\0" + salt.encode())] if salt else []
    if tags:
        said += [(b"TIT2", text(tags[0])), (b"TPE1", text(tags[1]))]
    return (id3(*said) if said else b"") + FRAME * frames


def aac(salt: str = "") -> bytes:
    size = 200
    head = bytes((0xFF, 0xF1, 0x50, 0x80 | size >> 11, size >> 3 & 0xFF, 0x1F, 0xFC))
    return (head + salt.encode()[:100].ljust(size - 7, b"\0")) * 100


def _comments(tags: Tags | None) -> bytes:
    said = [f"TITLE={tags[0]}", f"ARTIST={tags[1]}"] if tags else []
    packed = [struct.pack("<I", len(each.encode())) + each.encode() for each in said]
    return struct.pack("<I", 0) + struct.pack("<I", len(said)) + b"".join(packed)


def flac(salt: str = "", tags: Tags | None = None) -> bytes:
    """Ten seconds."""
    rate, samples = 44100, 441000
    packed = (rate << 44 | 1 << 41 | 15 << 36 | samples).to_bytes(8, "big")
    info = b"\x10\0\x10\0" + bytes(6) + packed + salt.encode()[:16].ljust(16, b"\0")
    said = _comments(tags)
    blocks = b"\0\0\0\x22" + info + b"\x84" + len(said).to_bytes(3, "big") + said
    return b"fLaC" + blocks + bytes(5000)


def wav(salt: str = "", tags: Tags | None = None) -> bytes:
    """Half a second."""
    said = b""
    if tags:
        for name, value in zip((b"INAM", b"IART"), tags, strict=True):
            data = value.encode() + b"\0" * (2 - len(value.encode()) % 2)
            said += name + struct.pack("<I", len(data)) + data
        said = b"LIST" + struct.pack("<I", len(said) + 4) + b"INFO" + said
    form = b"fmt " + struct.pack("<IHHIIHH", 16, 1, 2, 44100, 176400, 4, 16)
    data = salt.encode().ljust(88200, b"\0")
    body = b"WAVE" + said + form + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def page(packet: bytes, *, first: bool, granule: int = 0, serial: int = 1) -> bytes:
    """A page of Ogg with one packet."""
    sizes = bytes([255] * (len(packet) // 255) + [len(packet) % 255])
    flag = 2 if first else 0
    head = b"OggS\0" + bytes([flag]) + struct.pack("<qIII", granule, serial, 0, 0)
    return head + bytes([len(sizes)]) + sizes + packet


def ogg(salt: str = "", tags: Tags | None = None) -> bytes:
    """Vorbis, four seconds."""
    head = b"\x01vorbis" + struct.pack("<IBIiiiBB", 0, 2, 44100, 0, 128000, 0, 0xB8, 1)
    pages = [page(head, first=True), page(b"\x03vorbis" + _comments(tags), first=False)]
    pages += [page(salt.encode() + bytes(50), first=False, granule=44100 * 4)] * 4
    return b"".join(pages)


def opus(salt: str = "", tags: Tags | None = None) -> bytes:
    """Four seconds."""
    head = b"OpusHead" + struct.pack("<BBHIhB", 1, 2, 0, 48000, 0, 0)
    pages = [page(head, first=True), page(b"OpusTags" + _comments(tags), first=False)]
    pages += [page(salt.encode() + bytes(50), first=False, granule=48000 * 4)] * 4
    return b"".join(pages)


def box(name: bytes, *inner: bytes) -> bytes:
    body = b"".join(inner)
    return struct.pack(">I", len(body) + 8) + name + body


def trak(what: bytes, codec: bytes) -> bytes:
    """A track of an mp4: ``soun`` or ``vide``, in ``codec``."""
    described = box(b"stsd", struct.pack(">II", 0, 1), box(codec, bytes(80)))
    handler = box(b"hdlr", bytes(8), what, bytes(13))
    return box(b"trak", box(b"mdia", handler, box(b"minf", box(b"stbl", described))))


def m4a(
    salt: str = "", tags: Tags | None = None, traks: tuple[bytes, ...] | None = None
) -> bytes:
    """Seven seconds; its index after the sound, as phones write it."""
    said = b""
    for name, value in zip((b"\xa9nam", b"\xa9ART"), tags or (), strict=False):
        said += box(name, box(b"data", struct.pack(">II", 1, 0), value.encode()))
    meta = box(b"udta", box(b"meta", bytes(4), box(b"ilst", said)))
    long = box(b"mvhd", struct.pack(">5I", 0, 0, 0, 1000, 7000), bytes(80))
    inner = traks if traks is not None else (trak(b"soun", b"mp4a"),)
    return (
        box(b"ftyp", b"M4A \0\0\0\0")
        + box(b"mdat", salt.encode(), bytes(5000))
        + box(b"moov", long, *inner, meta)
    )


KINDS = {
    "mp3": (mp3, "audio/mpeg"),
    "aac": (aac, "audio/aac"),
    "flac": (flac, "audio/flac"),
    "wav": (wav, "audio/wav"),
    "ogg": (ogg, "audio/ogg"),
    "opus": (opus, "audio/ogg"),
    "m4a": (m4a, "audio/mp4"),
}
