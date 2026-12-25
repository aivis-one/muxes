"""Starter sets of the tests: packages made on the way of sounds nobody owns, and sets
put into the database by hand."""

import hashlib
from collections.abc import Sequence
from pathlib import Path

import yaml

from app.music.places import SET
from app.starter.keep import Keeper
from app.worker.pulse import Loop
from tests.conftest import query_scalar
from tests.heard import heard
from tests.s3_double import Double
from tests.working import by_worker

CURRENT = (
    "SELECT string_agg(title, ',' ORDER BY place) FROM starter_files "
    "WHERE place IS NOT NULL"
)
SAID = "SELECT array_to_string(said, '|') FROM starter"
FILES = "SELECT string_agg('/music/{}/' || id, ' ') FROM starter_files"


def sound(name: str) -> bytes:
    """A track of its own for every ``name``."""
    pitch = 200 + int(hashlib.sha256(name.encode()).hexdigest(), 16) % 2000
    return heard("flac", 6, pitch=pitch)


def entry(number: int, name: str, **changed: object) -> dict[str, object]:
    good = {
        "file": f"{number:02}.flac",
        "title": name,
        "artist": f"by {name}",
        "source": f"https://music.example.test/{number}",
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
    }
    return {key: value for key, value in {**good, **changed}.items() if value != ...}


def write(at: Path, listed: object, files: dict[str, bytes]) -> Path:
    (at / "tracks").mkdir(parents=True)
    (at / "primer-package.yaml").write_text('schema: 1\ncontract: "1.0"\n')
    text = yaml.safe_dump({"tracks": listed}, allow_unicode=True, sort_keys=False)
    (at / "starter.yaml").write_text(text, encoding="utf-8")
    for name, body in files.items():
        (at / "tracks" / name).write_bytes(body)
    return at


def package(at: Path, *names: str) -> Path:
    """A good package of the tracks ``names``, in their order."""
    listed = [entry(number, name) for number, name in enumerate(names, 1)]
    bodies = {f"{at:02}.flac": sound(name) for at, name in enumerate(names, 1)}
    return write(at, listed, bodies)


def keep(database: str, storage: str | None, directory: Path, passes: int = 1) -> float:
    """What ``worker`` does with the package: ``passes`` of one process."""

    async def run(own: object) -> float:
        keeper = Keeper(own, Loop("starter", 60), directory)  # type: ignore[arg-type]
        for _ in range(passes):
            rest = await keeper.act()
        return rest

    return by_worker(database, storage, run)


def names_of(database: str) -> set[str]:
    """The files of the storage the database knows as the set's."""
    return set(str(query_scalar(database, FILES.format(SET)) or "").split())


def laid(database: str, s3: Double) -> str:
    """The set there is, once each of its files is found to lie in the storage."""
    assert names_of(database) <= set(s3.there)
    return str(query_scalar(database, CURRENT) or "")


def by_hand(titles: Sequence[str]) -> tuple[str, ...]:
    """SQL that makes ``titles`` the set, in their order, with no files."""
    return (
        "UPDATE starter_files SET place = NULL",
        *(
            "INSERT INTO starter_files VALUES (gen_random_uuid(), "  # noqa: S608
            f"encode(sha256('{title}'), 'hex'), 1000, '{title}', 'by {title}', "
            "'https://music.example.test/x', 'CC0', 'https://license.example.test/', "
            f"100, -14, 0, 99, {place}) ON CONFLICT (sha256) DO UPDATE "
            f"SET place = {place}"
            for place, title in enumerate(titles, 1)
        ),
    )
