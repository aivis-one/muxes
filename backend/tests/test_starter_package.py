"""The starter set as it comes: what is taken, and every way to be refused, by name."""

import asyncio
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from app.music import measure as music_measure
from app.music.kinds import NoMusic
from app.music.measure import RefusedError, Sound
from app.starter import package as form
from app.starter.package import Problem, listen, read
from tests.conftest import BACKEND
from tests.heard import heard
from tests.sounds import NOISE, m4a, trak
from tests.starters import entry, package, sound, write

VALIDATE = BACKEND / "app" / "starter" / "validate.py"


def said(at: Path) -> list[str]:
    """All that is wrong, the sound too."""
    entries, problems = read(at)
    heard = [asyncio.run(listen(each)) for each in entries]
    return [each.said for each in (*problems, *heard) if isinstance(each, Problem)]


def one(
    at: Path, body: bytes | None = None, changed: dict[str, object] | None = None
) -> Path:
    """A package of one track with something of it changed."""
    good = sound("a") if body is None else body
    return write(at, [entry(1, "a", **(changed or {}))], {"01.flac": good})


def test_a_good_set_is_taken_as_it_is_written(tmp_path: Path) -> None:
    """In the order of the list, whatever the numbers of the files; a text as it is but
    for its spaces; the names with a dot are nobody's business."""
    listed = [
        entry(7, "Б <b>x</b>", artist="  two \n words "),
        entry(3, "a", file="03.flac"),
    ]
    files = {"07.flac": sound("b"), "03.flac": sound("a"), ".DS_Store": b"x"}
    at = write(tmp_path / "set", listed, files)
    entries, problems = read(at)
    assert problems == []
    assert [(each.title, each.artist, each.file.name) for each in entries] == [
        ("Б <b>x</b>", "two words", "07.flac"),
        ("a", "by a", "03.flac"),
    ]
    assert [each.kind for each in entries] == ["audio/flac"] * 2
    assert said(at) == []


HTTPS = "is not an address that begins with https://"
TEXT = "is not a text: put it in quotes"


@pytest.mark.parametrize(
    ("changed", "words"),
    [
        ({"title": ...}, "no title"),
        ({"title": ""}, "no title"),
        ({"title": None}, "no title"),
        ({"title": "\u0007 "}, "title is empty or longer than 200"),
        ({"title": "x" * 201}, "title is empty or longer than 200"),
        ({"title": 1999}, f"title {TEXT}"),
        ({"artist": ...}, "no artist"),
        ({"source": ...}, "no source"),
        ({"license": ...}, "no license"),
        ({"license_url": ...}, "no license_url"),
        ({"source": "http://example.test/"}, f"source {HTTPS}"),
        ({"source": "javascript:alert(1)//https://x.test"}, f"source {HTTPS}"),
        ({"source": "https://"}, f"source {HTTPS}"),
        ({"source": "https://a@example.test/"}, f"source {HTTPS}"),
        ({"source": "https://[x/"}, f"source {HTTPS}"),
        ({"source": "https://example.test/" + "x" * 500}, f"source {HTTPS}"),
        ({"license_url": "CC BY"}, f"license_url {HTTPS}"),
        ({"url": "https://example.test/"}, "it has a field that is not known"),
    ],
)
def test_what_is_written_of_a_track(
    changed: dict[str, object], words: str, tmp_path: Path
) -> None:
    assert said(one(tmp_path / "set", changed=changed)) == [f"01.flac: {words}"]


@pytest.mark.parametrize(
    ("body", "words"),
    [
        (b"", "it is empty"),
        (b"no music at all" * 99, form._WORDS[NoMusic.NOT_MUSIC]),
        (m4a(traks=(trak(b"soun", b"alac"),)), form._WORDS[NoMusic.ALAC]),
        (NOISE, form.UNPLAYABLE),
        (heard("flac", 6, volume="-90dB"), "nothing is heard in it"),
        (heard("flac", 2), "it has less than five seconds of sound"),
    ],
    ids=["empty", "text", "alac", "broken", "silent", "short"],
)
def test_what_a_file_is(body: bytes, words: str, tmp_path: Path) -> None:
    assert said(one(tmp_path / "set", body)) == [f"01.flac: {words}"]


def test_the_largest_file_and_one_byte_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = one(tmp_path / "set")
    size = len(sound("a"))
    monkeypatch.setattr(form, "FILE_LARGEST", size)
    assert said(at) == []
    monkeypatch.setattr(form, "FILE_LARGEST", size - 1)
    assert said(at) == ["01.flac: it is larger than 0 MB"]


def _absent(at: Path) -> None:
    (at / "tracks" / "01.flac").unlink()


def _no_folder(at: Path) -> None:
    _absent(at)
    (at / "tracks" / "02.flac").unlink()
    (at / "tracks").rmdir()


def _link(at: Path) -> None:
    _absent(at)
    (at / "tracks" / "01.flac").symlink_to(at / "tracks" / "02.flac")


def _twins(at: Path) -> None:
    (at / "tracks" / "02.flac").write_bytes(sound("a"))


def _extra(at: Path) -> None:
    (at / "tracks" / "Ivan Petrov.mp3").write_bytes(b"x")


def _list(text: str) -> Callable[[Path], None]:
    def spoil(at: Path) -> None:
        (at / "starter.yaml").write_text(text)

    return spoil


def _manifest(text: str) -> Callable[[Path], None]:
    def spoil(at: Path) -> None:
        (at / "primer-package.yaml").write_text(text)

    return spoil


def _no_list(at: Path) -> None:
    (at / "starter.yaml").unlink()


MISSING = "there is no such file"


@pytest.mark.parametrize(
    ("spoil", "words"),
    [
        (_absent, [f"01.flac: {MISSING}"]),
        (_no_folder, [f"01.flac: {MISSING}", f"02.flac: {MISSING}"]),
        (_link, [f"01.flac: {MISSING}"]),
        (_twins, ["02.flac: it is the same file as 01.flac"]),
        (_extra, ["1 files in tracks/ that starter.yaml does not name"]),
        (_no_list, [f"starter.yaml: {MISSING}"]),
        (_list(""), ["starter.yaml: it is not a list under the word tracks"]),
        (_list("tracks: []"), ["starter.yaml: it has no tracks"]),
        (_list("tracks: 1"), ["starter.yaml: it has no tracks"]),
        (_list("tracks:\n  - a: 'x"), ["starter.yaml: it cannot be read, line 2"]),
        (
            _list("tracks:\n  - {title: a, title: b}"),
            ["starter.yaml: a field is written twice in one track"],
        ),
        (_list("tracks: " + "[" * 5000), ["starter.yaml: it cannot be read"]),
        (_list("#" * 2**20 + "#"), ["starter.yaml: it is too long"]),
        (_manifest("schema: 1"), ['primer-package.yaml: contract is not "1.0"']),
        (
            _manifest('schema: 1\ncontract: "2.0"'),
            ['primer-package.yaml: contract is not "1.0"'],
        ),
    ],
)
def test_what_a_package_is(
    spoil: Callable[[Path], None], words: list[str], tmp_path: Path
) -> None:
    at = package(tmp_path / "set", "a", "b")
    spoil(at)
    found = [each for each in said(at) if not each.startswith("2 files")]
    assert found == words


def test_a_name_of_a_person_is_shown_to_the_maker_alone(tmp_path: Path) -> None:
    """Not to ``/health``: there the track is told by its place, the extra by number."""
    listed = [entry(1, "a", file="Ivan Petrov.flac"), entry(2, "b"), 5, {}]
    files = {"Ivan Petrov.flac": sound("a"), "02.flac": sound("b"), "Olga.mp3": b"x"}
    _, problems = read(write(tmp_path / "set", listed, files))
    assert [each.said for each in problems][:2] == [
        "track 1 of starter.yaml: its file is not named by a number, as 01.mp3",
        "track 3 of starter.yaml: it is not a list of fields",
    ]
    assert problems[2].said == "track 4 of starter.yaml: no file"
    assert not any(name in each.said for each in problems for name in ("Ivan", "Olga"))
    shown = " ".join(each.shown for each in problems)
    assert "('Ivan Petrov.flac')" in shown
    assert "'Olga.mp3'" in shown


def test_two_hundred_and_no_more(tmp_path: Path) -> None:
    listed = [entry(1, "a")] * 201
    at = write(tmp_path / "set", listed, {"01.flac": sound("a")})
    assert said(at) == ["starter.yaml: it has 201 tracks, 200 are the most"]
    listed.pop()
    at = write(tmp_path / "less", listed, {"01.flac": sound("a")})
    assert len(said(at)) == 199  # each but the first is the same file


def test_a_track_refused_once_is_listened_to_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server that was busy is no fault of a file."""
    (track,), _ = read(one(tmp_path / "set"))
    true, tries = music_measure.measure, []

    async def busy(*args: object) -> object:
        tries.append(1)
        if len(tries) == 1:
            raise RefusedError
        return await true(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(form, "measure", busy)
    assert isinstance(asyncio.run(listen(track)), Sound)
    assert len(tries) == 2


def _validate(*args: str) -> tuple[int, str]:
    """As the machine runs it: the file itself, and the path of the code."""
    env = {"PYTHONPATH": str(BACKEND), "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run(
        [sys.executable, str(VALIDATE), *args],
        env=env,
        cwd="/",
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


def test_the_command_of_the_machine(tmp_path: Path) -> None:
    good = package(tmp_path / "good", "a", "b")
    assert _validate(str(good)) == (0, "validate-starter: ok, 2 track(s)\n")
    bad = write(
        tmp_path / "bad",
        [entry(1, "a", license=...), entry(2, "b")],
        {"01.flac": sound("a"), "02.flac": NOISE},
    )
    code, text = _validate(str(bad))
    assert code == 1
    assert text.splitlines() == [
        "validate-starter: 01.flac: no license",
        f"validate-starter: 02.flac: {form.UNPLAYABLE}",
        "validate-starter: refused, 2 problem(s)",
    ]
    assert _validate(str(tmp_path / "none"))[0] == 1
    assert _validate()[0] == _validate("a", "b")[0] == 2
    assert os.path.isdir(good)
