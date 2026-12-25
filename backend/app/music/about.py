"""What a track is called and how long it is: by its own tags, else by its file's
name.

The tags are read by ``tinytag``, which believes a file: one of 50 MB made to
harm keeps it busy for 24 s or takes 100 MB. So it reads through ``Few``, which
stops it after so much: the same file is given up in a quarter of a second, and
ten times what a long good one needs is left. A file it cannot read is a track all
the same.

Old programs wrote Cyrillic of Windows into tags under the mark of Latin-1, and it
is read as such: ``mended`` puts it right.

All of it is somebody's text: it goes through ``clean_name``, as the name of a party
does, is cut at ``LONGEST`` characters, and is never written to the log.
"""

import re
from dataclasses import dataclass
from typing import BinaryIO, cast

from tinytag import TinyTag, TinyTagException

from app.music.kinds import AAC
from app.parties.plan import clean_name

LONGEST = 200
DAY_S = 24 * 3600

READS_MOST = 200_000
READ_LARGEST = 2**20
BYTES_MOST = 4 * 2**20

# The expressions below take the square of a length.
_NAME_LONGEST = 250
_EXTENSION = re.compile(r"(?i)\.(mp3|m4a|mp4|aac|flac|wav|ogg|oga|opus)$")
_SITE = re.compile(r"(?i)[(\[]?\b(?:[\w-]+\.)+(?:ru|com|net|org|fm|su|info)\b[)\]]?")
# "01. Artist - Title", "01 - Artist - Title": the number in an album.
_NUMBER = re.compile(r"^\d\d?(?:\.\s*(?=[^\W\d])|\s-\s(?=.*\s-\s))")


class TooMuchError(Exception):
    """The reader of tags asks for more than any good file needs."""


class Few:
    """A file that gives itself so many times and no more."""

    def __init__(self, file: BinaryIO) -> None:
        self._file = file
        self._reads = 0
        self._bytes = 0

    def read(self, size: int = -1) -> bytes:
        self._reads += 1
        if self._reads > READS_MOST or not 0 <= size <= READ_LARGEST:
            raise TooMuchError
        got = self._file.read(size)
        self._bytes += len(got)
        if self._bytes > BYTES_MOST:
            raise TooMuchError
        return got

    def seek(self, offset: int, whence: int = 0) -> int:
        return self._file.seek(offset, whence)

    def tell(self) -> int:
        return self._file.tell()


@dataclass(frozen=True)
class About:
    title: str
    artist: str
    seconds: float | None


def _high(each: str) -> bool:
    """A letter of Cyrillic, read as Latin-1."""
    return "\xc0" <= each <= "\xff" or each in "\xa8\xb8"


def mended(text: str) -> str:
    """``text``, or what it was before it was read as Latin-1: when its words are
    whole of such letters, and most of its letters are. A name in French or German
    has its few among plain ones."""
    plain = 0
    high = 0
    for word in text.split():
        of_word = sum(map(_high, word))
        others = sum(each.isalpha() and not _high(each) for each in word)
        if of_word and others:
            return text
        high, plain = high + of_word, plain + others
    if not high or high < plain:
        return text
    try:
        return text.encode("latin-1").decode("cp1251")
    except UnicodeError:
        return text


def _kept(text: str) -> str:
    return clean_name(text)[:LONGEST].strip()


def _of_tag(text: str | None) -> str:
    # Mended first: a dash of Windows, read as Latin-1, is a control character.
    return _kept(mended((text or "")[: LONGEST * 5]))


def by_words(title: str, artist: str, name: str) -> tuple[str, str]:
    """The title and the artist of a file that is not here, by what is said of it."""
    given = _of_tag(title)
    of_name = ("", "") if given else by_name(name)
    return given or of_name[0], _of_tag(artist) or of_name[1]


def by_name(name: str) -> tuple[str, str]:
    """The title and the artist in the name of a file: without its folder, its
    kind, its number and the site it is from. The version stays: a song and its
    remix are two."""
    name = re.split(r"[/\\]", _EXTENSION.sub("", name.strip()))[-1][:_NAME_LONGEST]
    text = _SITE.sub(" ", clean_name(name.replace("_", " "))).strip()
    text = _NUMBER.sub("", text)
    artist, dash, title = text.partition(" - ")
    if dash and artist.strip() and title.strip():
        return _kept(title), _kept(artist)
    return _kept(text.strip(" -")), ""


def about(file: BinaryIO, kind: str, name: str) -> About:
    """What is known of the music in ``file``."""
    title, artist, seconds = "", "", None
    file.seek(0)
    try:
        # It takes the frames of ADTS for those of an mp3 and counts them wrong.
        tags = TinyTag.get(file_obj=cast(BinaryIO, Few(file)), duration=kind != AAC)
    except TinyTagException:
        pass
    else:
        title = _of_tag(tags.title)
        artist = _of_tag(tags.artist)
        if tags.duration is not None and 0 < tags.duration <= DAY_S:
            seconds = tags.duration
    if not title:
        title, of_name = by_name(name)
        artist = artist or of_name
    return About(title=title, artist=artist, seconds=seconds)
