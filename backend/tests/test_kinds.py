"""What a file is and what it says of itself. The files are made by hand; those of
real encoders were tried where there is one, and CI has none."""

import io
import os
import struct
import zipfile

import pytest

from app.music import about as about_module
from app.music.about import About, Few, TooMuchError, about, by_name, mended
from app.music.kinds import WINDOW, NoMusic, kind_of
from tests.sounds import (
    FRAME,
    KINDS,
    aac,
    box,
    flac,
    id3,
    m4a,
    mp3,
    ogg,
    opus,
    page,
    text,
    trak,
    wav,
)


def kind(data: bytes) -> str:
    return str(kind_of(io.BytesIO(data)))


@pytest.mark.parametrize("name", KINDS)
def test_each_kind_is_told_by_its_bytes(name: str) -> None:
    make, media = KINDS[name]
    assert kind(make()) == media
    assert kind(make("salt")) == media


def _stored(data: bytes) -> bytes:
    """An archive that has ``data`` as it is, a few bytes from its beginning."""
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("x.mp3", data)
    return file.getvalue()


NOT_MUSIC = {
    "nothing": b"",
    "a byte": b"x",
    "a text": "Песня для мухи\n".encode() * 999,
    "a text in utf-16": "Песня".encode("utf-16") * 999,
    "a page": b"<!doctype html><script>alert(1)</script>" * 99,
    "a jpeg": b"\xff\xd8\xff\xe0\0\x10JFIF" + b"\xff\0" * 9999,
    "a png": b"\x89PNG\r\n\x1a\n" + bytes(9999),
    "an archive of music": _stored(mp3()),
    "zeros": bytes(99999),
    "a tag and no sound": id3((b"TIT2", text("x"))) + b"\0" * 99999,
    "a tag and half of it": id3((b"TIT2", text("x")))[:12],
    "two frames": FRAME * 2,
    "a third cut": (FRAME * 3)[:-1],
    "frames of two streams": FRAME + b"\xff\xfb\x94\x00" + bytes(380) + FRAME * 9,
    "layer II": (b"\xff\xfd\x80\x00" + bytes(361)) * 9,
    "frames past the window": id3((b"X", b"")) + b"x" * WINDOW + FRAME * 9,
    "a flac of no rate": b"fLaC\0\0\0\x22" + bytes(999),
    "half a flac": flac()[:30],
    "a wav of no sound": wav()[:12] + b"LIST" + struct.pack("<I", 4) + b"INFO",
    "a wav with nothing in it": wav()[:36] + b"data\0\0\0\0",
    "a wav in ADPCM": wav().replace(b"fmt \x10\0\0\0\x01", b"fmt \x10\0\0\0\x02"),
    "a riff of a picture": b"RIFF\0\0\0\0WEBP" + bytes(99),
    "speex": page(b"Speex   " + bytes(72), first=True) + bytes(99),
    "a video in ogg": page(b"\x80theora" + bytes(35), first=True, serial=2) + ogg(),
    "a video": m4a(traks=(trak(b"vide", b"avc1"), trak(b"soun", b"mp4a"))),
    "a video last": m4a(traks=(trak(b"soun", b"mp4a"), trak(b"vide", b"avc1"))),
    "a protected song": m4a(traks=(trak(b"soun", b"drms"),)),
    "an mp4 of nothing": m4a(traks=()),
    "a picture in the box": box(b"ftyp", b"heic") + bytes(99),
    "boxes with no end": box(b"ftyp") + box(b"free") * 9999,
}


@pytest.mark.parametrize("name", NOT_MUSIC)
def test_what_is_no_music(name: str) -> None:
    assert kind(NOT_MUSIC[name]) == "not_music"


def test_alac_is_told_apart() -> None:
    assert kind(m4a(traks=(trak(b"soun", b"alac"),))) == "alac"
    assert NoMusic.ALAC in tuple(NoMusic)


def test_what_is_music_all_the_same() -> None:
    """Odd files that play."""
    skeleton = page(b"fishead\0" + bytes(56), first=True, serial=9)
    for odd, media in (
        (bytes(2000) + mp3(), "audio/mpeg"),  # zeros first
        (id3((b"TIT2", text("x"))) + b"junk" * 99 + mp3(), "audio/mpeg"),
        (mp3("x")[:-99] + os.urandom(50_000), "audio/mpeg"),  # broken further on
        (id3((b"TIT2", text("x"))) + flac(), "audio/flac"),
        (id3((b"TIT2", text("x"))) + aac(), "audio/aac"),
        (skeleton + opus(), "audio/ogg"),
        (page(b"\x7fFLAC" + bytes(40), first=True) + bytes(99), "audio/ogg"),
        (wav().replace(b"\x01\0\x02\0\x44", b"\x03\0\x02\0\x44"), "audio/wav"),
    ):
        assert kind(odd) == media
    padded = b"\xff\xfb\x92\x00" + bytes(414)  # a byte longer
    assert kind((padded + FRAME) * 5) == "audio/mpeg"
    # MPEG 2, 22050 Hz, 32 kbit/s: frames half as long
    assert kind((b"\xff\xf3\x40\xc4" + bytes(100)) * 5) == "audio/mpeg"


# -- what it says of itself ------------------------------------------------------


def told(data: bytes, name: str = "x.mp3") -> About:
    file = io.BytesIO(data)
    return about(file, str(kind_of(file)), name)


@pytest.mark.parametrize(
    ("name", "seconds"),
    [("mp3", 26.12), ("flac", 10), ("wav", 0.5), ("ogg", 4), ("opus", 4), ("m4a", 7)],
)
def test_the_tags_are_read(name: str, seconds: float) -> None:
    tags = ("Песня <b>x</b>", "Группа")
    makes = {"mp3": mp3, "flac": flac, "wav": wav, "ogg": ogg, "opus": opus, "m4a": m4a}
    found = told(makes[name](tags=tags))
    assert (found.title, found.artist) == tags
    assert found.seconds == pytest.approx(seconds, abs=0.01)


def test_with_no_tags_the_name_is_asked() -> None:
    named = told(mp3(), "Группа - Песня.mp3")
    assert (named.title, named.artist) == ("Песня", "Группа")
    assert named.seconds == pytest.approx(26.12, abs=0.01)
    # the frames of ADTS are not counted
    looks = b"\xff\xfb\x10\x00" + bytes(189)  # as a frame of an mp3 does
    for sound in (aac(), aac().replace(bytes(193), looks)):
        assert told(sound, "x.aac") == About("x", "", None)
    # an artist alone in the tags, a title in the name
    only = id3((b"TPE1", text("Группа"))) + FRAME * 99
    assert told(only, "Другая - Песня.mp3").title == "Песня"
    assert told(only, "Другая - Песня.mp3").artist == "Группа"


def test_a_text_of_tags_is_cleaned_and_cut() -> None:
    long = told(mp3(tags=("ы" * 1000, " a\x07\n b  ")))
    assert (long.title, long.artist) == ("ы" * 200, "a b")
    old = id3((b"TIT2", b"\0" + "Ёлка — «Песня»".encode("cp1251"))) + FRAME * 99
    assert told(old).title == "Ёлка — «Песня»"


@pytest.mark.parametrize(
    ("given", "good"),
    [
        ("Ïåñíÿ", "Песня"),
        ("Ïåñíÿ 2 Mix", "Песня 2 Mix"),
        ("¨ëêà", "Ёлка"),
        ("Björk", "Björk"),
        ("Été", "Été"),
        ("À la carte", "À la carte"),
        ("Песня", "Песня"),
        ("Ïåñíÿ \x98", "Ïåñíÿ \x98"),
        ("Ïåñíÿ Ж", "Ïåñíÿ Ж"),
        ("plain", "plain"),
        ("", ""),
    ],
)
def test_cyrillic_read_as_latin(given: str, good: str) -> None:
    assert mended(given) == good


@pytest.mark.parametrize(
    ("name", "title", "artist"),
    [
        ("Группа - Песня.mp3", "Песня", "Группа"),
        ("01. Группа - Песня (Remix) [muzon.ru].mp3", "Песня (Remix)", "Группа"),
        ("07 - A - B feat. C.flac", "B feat. C", "A"),
        ("A_-_B.ogg", "B", "A"),
        ("99 - Песня.mp3", "Песня", "99"),
        ("A - B - C.mp3", "B - C", "A"),
        ("без расширения", "без расширения", ""),
        ("v1.2", "v1.2", ""),
        ("../../etc/x.mp3", "x", ""),
        ("C:\\music\\x.WAV", "x", ""),
        ("a\0b.mp3", "ab", ""),
        ("   .mp3", "", ""),
        (".mp3", "", ""),
        ("", "", ""),
        (" - x.mp3", "x", ""),
        ("<img src=x>.mp3", "<img src=x>", ""),
    ],
)
def test_the_name_of_a_file(name: str, title: str, artist: str) -> None:
    assert by_name(name) == (title, artist)


def test_a_name_with_no_end_takes_no_time() -> None:
    for each in ("a.", "a-", " - ", "(", "é"):
        title, artist = by_name(each * 500_000 + ".mp3")
        assert max(len(title), len(artist)) <= 200


# -- a file made to harm ---------------------------------------------------------


def _harmful() -> dict[str, bytes]:
    many = 6 * 2**20
    size = bytes(many >> shift & 0x7F for shift in (21, 14, 7, 0))
    big = b"TIT2" + struct.pack(">I", many - 10) + b"\0\0\3" + b"a" * many
    junk = b"ID3\x04\0\0\0\0\0\0" + FRAME * 3 + b"\xff\0" * (many // 2)
    return {
        "a title of six megabytes": b"ID3\x03\0\0" + size + big + FRAME * 9,
        "no frames for megabytes": junk[:10] + junk[10 + 3 * len(FRAME) :],
        "boxes": box(b"ftyp") + box(b"free") * (many // 8),
    }


@pytest.mark.parametrize("name", _harmful())
def test_the_reader_of_tags_is_stopped(name: str) -> None:
    """It is given up, and the file is called by its name."""
    file = io.BytesIO(_harmful()[name])
    assert about(file, "audio/mpeg", "a - b.mp3") == About("b", "a", None)


def test_a_reader_is_given_so_much(monkeypatch: pytest.MonkeyPatch) -> None:
    def few() -> Few:
        return Few(io.BytesIO(bytes(9 * 2**20)))

    assert len(few().read(2**20)) == 2**20
    for size in (2**20 + 1, -1):
        with pytest.raises(TooMuchError):
            few().read(size)
    file = few()
    for _ in range(4):
        file.read(2**20)
    with pytest.raises(TooMuchError):
        file.read(1)
    file = few()
    monkeypatch.setattr(about_module, "READS_MOST", 3)
    for _ in range(3):
        file.read(0)
    with pytest.raises(TooMuchError):
        file.read(0)


def test_a_long_good_file_is_read_through() -> None:
    """An hour of Ogg, whose length is in its last page alone, and a cover of ten
    megabytes before the title."""
    pages = [ogg()] + [page(bytes(50), first=False, granule=44100 * 3600)] * 20_000
    assert told(b"".join(pages)).seconds == 3600
    cover = (b"APIC", b"\0image/png\0\3\0" + bytes(10 * 2**20))
    assert told(id3(cover, (b"TIT2", text("Песня"))) + FRAME * 99).title == "Песня"


def test_a_length_that_is_none() -> None:
    day = page(bytes(50), first=False, granule=44100 * 86401)
    assert told(ogg() + day * 2).seconds is None
    assert told(flac().replace((441000).to_bytes(4, "big"), bytes(4))).seconds is None
