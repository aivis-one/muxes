"""The starter set as it comes: a directory the machine mounts, checked here.

    primer-package.yaml     schema: 1, contract: "1.0" -- the machine's
    starter.yaml            what is known of every track, in the order of the set
    tracks/01.mp3 ...       the files, named by numbers

Two ask for the check, and it is one: ``validate-starter`` before the machine mounts a
package, and ``worker`` before it takes a set. The machine only warns of a package that
is refused and mounts it all the same, so it is ``worker``'s no that counts.

A set is taken whole or not at all. A file nobody described is refused as well: nothing
says under what license it is. Names that begin with a dot are not looked at.

A ``Problem`` has two texts. ``said`` goes to ``/health`` and to the log: it has a name
of a file only when the name is a number, for any other may be a person's. ``shown`` is
for whoever makes the set and has the name as it is."""

import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from app.core.storage_registry import RegistryError, UniqueKeyLoader
from app.music.kinds import NoMusic, kind_of
from app.music.measure import RefusedError, Sound, Verdict, measure
from app.music.places import FILE_LARGEST, TRACKS_MOST
from app.parties.plan import clean_name

MANIFEST = "primer-package.yaml"
LIST = "starter.yaml"
TRACKS = "tracks"

FIELDS = ("file", "title", "artist", "source", "license", "license_url")
LIST_LARGEST = 2**20
TEXT_LONGEST = 200
ADDRESS_LONGEST = 500
MEASURE_S = 180.0
TRIES = 2

_CONTRACT = re.compile(r"1\.\d+")
_FILE = re.compile(r"\d{2,3}\.(mp3|m4a|aac|flac|wav|ogg|opus)", re.ASCII)
_ADDRESS = re.compile(r"https://[^\s\\<>\"'`{}|^]+")

_WORDS = {
    NoMusic.NOT_MUSIC: "it is not music of a kind the product plays",
    NoMusic.ALAC: "it is ALAC, which browsers do not play: save it as AAC or MP3",
    Verdict.SILENT: "nothing is heard in it",
    Verdict.SHORT: "it has less than five seconds of sound",
}
UNPLAYABLE = "it does not play: the file is broken"


@dataclass(frozen=True)
class Problem:
    said: str
    shown: str


@dataclass(frozen=True)
class Entry:
    """A track of the set: its file and what is written of it."""

    file: Path
    kind: str
    sha256: str
    size: int
    title: str
    artist: str
    source: str
    license: str
    license_url: str


def _same(text: str) -> Problem:
    return Problem(said=text, shown=text)


def _yaml(path: Path) -> object:
    """What the file says; a ``ValueError`` has the words for what is wrong."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("there is no such file")
    if path.stat().st_size > LIST_LARGEST:
        raise ValueError("it is too long")
    try:
        # The loader is SafeLoader with one refusal more.
        text = path.read_text(encoding="utf-8")
        found: object = yaml.load(text, Loader=UniqueKeyLoader)  # noqa: S506
    except yaml.MarkedYAMLError as error:
        mark = error.problem_mark
        at = f", line {mark.line + 1}" if mark is not None else ""
        raise ValueError(f"it cannot be read{at}") from None
    except RegistryError:
        raise ValueError("a field is written twice in one track") from None
    except (yaml.YAMLError, ValueError, RecursionError, TypeError):
        raise ValueError("it cannot be read") from None
    return found


def _manifest(directory: Path) -> Iterator[Problem]:
    try:
        raw = _yaml(directory / MANIFEST)
    except ValueError as error:
        yield _same(f"{MANIFEST}: {error}")
        return
    contract = raw.get("contract") if isinstance(raw, dict) else None
    if not isinstance(contract, str) or not _CONTRACT.fullmatch(contract):
        yield _same(f'{MANIFEST}: contract is not "1.0"')


def _list(directory: Path) -> list[object]:
    raw = _yaml(directory / LIST)
    if not isinstance(raw, dict) or set(raw) != {"tracks"}:
        raise ValueError("it is not a list under the word tracks")
    tracks = raw["tracks"]
    if not isinstance(tracks, list) or not tracks:
        raise ValueError("it has no tracks")
    if len(tracks) > TRACKS_MOST:
        raise ValueError(f"it has {len(tracks)} tracks, {TRACKS_MOST} are the most")
    return tracks


def _is_address(value: str) -> bool:
    if len(value) > ADDRESS_LONGEST or not _ADDRESS.fullmatch(value):
        return False
    try:
        parts = urlsplit(value)
        return bool(parts.hostname) and "@" not in parts.netloc
    except ValueError:
        return False


def _texts(raw: dict[object, object]) -> tuple[dict[str, str], list[str]]:
    """The fields as they are kept, and what is wrong with them."""
    kept: dict[str, str] = {}
    wrong = []
    if set(raw) - set(FIELDS):
        wrong.append("it has a field that is not known")
    for name in FIELDS[1:]:
        value = raw.get(name)
        if value is None or value == "":
            wrong.append(f"no {name}")
            continue
        if not isinstance(value, str):
            wrong.append(f"{name} is not a text: put it in quotes")
            continue
        if name in ("source", "license_url"):
            kept[name] = value
            if not _is_address(value):
                wrong.append(f"{name} is not an address that begins with https://")
            continue
        kept[name] = clean_name(value)
        if not 0 < len(kept[name]) <= TEXT_LONGEST:
            wrong.append(f"{name} is empty or longer than {TEXT_LONGEST}")
    return kept, wrong


def _file(path: Path) -> tuple[str, str, int] | str:
    """Its kind, its fingerprint and its size, or what is wrong with it."""
    if path.is_symlink() or not path.is_file():
        return "there is no such file"
    size = path.stat().st_size
    if size == 0:
        return "it is empty"
    if size > FILE_LARGEST:
        return f"it is larger than {FILE_LARGEST // 2**20} MB"
    with path.open("rb") as file:
        kind = kind_of(file)
        if isinstance(kind, NoMusic):
            return _WORDS[kind]
        file.seek(0)
        return kind, hashlib.file_digest(file, "sha256").hexdigest(), size


def _entry(
    directory: Path, number: int, raw: object, before: dict[str, str]
) -> tuple[str | None, Entry | list[Problem]]:
    """The name of the file, if it is one, and the track or what is wrong with it;
    ``before`` -- the fingerprints of those above, by the name of each."""
    nameless = f"track {number} of {LIST}"
    if not isinstance(raw, dict):
        return None, [_same(f"{nameless}: it is not a list of fields")]
    name = raw.get("file")
    kept, wrong = _texts(raw)
    found: tuple[str, str, int] | str | None = None
    if not isinstance(name, str) or not name:
        name, where = None, nameless
        wrong.insert(0, "no file")
    elif not _FILE.fullmatch(name):
        where = nameless
        wrong.insert(0, "its file is not named by a number, as 01.mp3")
    else:
        where = name
        found = _file(directory / TRACKS / name)
        if isinstance(found, str):
            wrong.append(found)
        elif found[1] in before:
            wrong.append(f"it is the same file as {before[found[1]]}")
        else:
            before[found[1]] = name
    if wrong or found is None or isinstance(found, str) or name is None:
        shown = where if name in (None, where) else f"{where} ({name!r})"
        return name, [Problem(f"{where}: {each}", f"{shown}: {each}") for each in wrong]
    kind, sha256, size = found
    return name, Entry(
        file=directory / TRACKS / name, kind=kind, sha256=sha256, size=size, **kept
    )


def _extra(directory: Path, named: set[str]) -> Iterator[Problem]:
    folder = directory / TRACKS
    if not folder.is_dir():
        return
    there = sorted(each.name for each in folder.iterdir())
    extra = [each for each in there if each not in named and not each.startswith(".")]
    if extra:
        text = f"files in {TRACKS}/ that {LIST} does not name"
        yield Problem(f"{len(extra)} {text}", f"{text}: {', '.join(map(repr, extra))}")


def read(directory: Path) -> tuple[list[Entry], list[Problem]]:
    """The tracks of the set in their order, and everything that is wrong with it but
    how it sounds. It reads every file whole: not for the loop."""
    problems = list(_manifest(directory))
    try:
        listed = _list(directory)
    except ValueError as error:
        return [], [*problems, _same(f"{LIST}: {error}")]
    entries, named = [], set()
    before: dict[str, str] = {}
    for number, raw in enumerate(listed, 1):
        name, found = _entry(directory, number, raw, before)
        if name is not None:
            named.add(name)
        if isinstance(found, Entry):
            entries.append(found)
        else:
            problems += found
    return entries, [*problems, *_extra(directory, named)]


async def listen(entry: Entry) -> Sound | Problem:
    """The measure of a track, or why it is no good. ``NoCageError`` -- nothing can be
    measured here, and it is no fault of the set."""
    for _ in range(TRIES):
        try:
            with entry.file.open("rb") as file:
                heard = await measure(file, MEASURE_S)
        except RefusedError:
            continue
        if isinstance(heard, Sound):
            return heard
        return _same(f"{entry.file.name}: {_WORDS[heard]}")
    return _same(f"{entry.file.name}: {UNPLAYABLE}")
