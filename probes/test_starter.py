"""Probes of MX-18 on a server: the starter set comes from the package the machine binds
to the worker, by itself, into the real storage, and is read through both proxies."""

import json
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID

import pytest

from probes.chain import Chain
from probes.docker import LABEL, docker
from probes.test_music import PARTIES, new_party, said, tracks
from probes.test_signin import Browser
from probes.test_worker import left, sound, until

SET = UUID("f3b1c0de-5e7a-4c11-9a5d-0d15c0ba11ad")
UNUSED = (
    "SELECT count(*) FROM starter_files WHERE NOT EXISTS "
    "(SELECT FROM tracks WHERE starter_id = starter_files.id)"
)
WARNINGS = (
    "import json, urllib.request; "
    "print(json.dumps(json.load(urllib.request.urlopen('http://app:8000/health'))"
    ".get('warnings', [])))"
)


def package(at: Path, bodies: list[bytes], license_name: str = "CC0 1.0") -> Path:
    """A set of ``bodies``, read by anybody, as git gives it to the machine."""
    (at / "tracks").mkdir(parents=True)
    (at / "primer-package.yaml").write_text('schema: 1\ncontract: "1.0"\n')
    lines = ["tracks:"]
    for number, body in enumerate(bodies, 1):
        (at / "tracks" / f"{number:02}.wav").write_bytes(body)
        lines += [
            f"  - file: {number:02}.wav",
            f"    title: Probe {number}",
            "    artist: Nobody",
            f"    source: https://music.example.test/{number}",
            f'    license: "{license_name}"',
            "    license_url: https://license.example.test/",
        ]
    (at / "starter.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for each in (at, *at.rglob("*")):
        each.chmod(0o755 if each.is_dir() else 0o644)
    return at


@pytest.fixture
def owner(chain: Chain) -> Iterator[Browser]:
    browser = Browser(chain)
    browser.sign_in("7000000018.Invented-Zoya")
    yield browser
    clear(chain)


def clear(chain: Chain) -> None:
    """No set, and nothing of it left behind: the server is one for all the probes, and
    others count what is left. The files of a set that went wait four minutes, for one
    may still be written: the moment is moved, and the worker deletes them when it
    starts."""
    chain.mount_starter(None)
    until(lambda: chain.sql(UNUSED) == "0")
    chain.kill_worker()
    chain.sql(f"UPDATE leftovers SET not_before = now() WHERE party_id = '{SET}'")  # noqa: S608
    chain.start_worker()
    until(lambda: left(chain) == "0")


def current(chain: Chain) -> str:
    return chain.sql("SELECT count(*) FROM starter_files WHERE place IS NOT NULL")


def warnings(chain: Chain) -> list[str]:
    found = json.loads(chain.in_worker(WARNINGS).splitlines()[-1])
    assert isinstance(found, list)
    return found


def links(chain: Chain, party: str) -> list[str]:
    """The links to the files of the party's tracks, in the order of the list."""
    files = chain.sql(
        "SELECT string_agg(starter_id::text, ' ' ORDER BY created_at) "  # noqa: S608
        f"FROM tracks WHERE party_id = '{party}'"
    )
    return [chain.link(SET, UUID(each)) for each in files.split()]


def read(chain: Chain, links: list[str]) -> list[bytes]:
    answers = [chain.ask("GET", link) for link in links]
    return [each.body if each.status == 200 else b"" for each in answers]


def test_probe_MX_18_the_set_comes_by_itself(
    chain: Chain, owner: Browser, tmp_path: Path
) -> None:
    """Into a storage that has none of it, with nobody's hand; one press, and the tracks
    are ready and read by their links, byte for byte. Refused, the next one leaves it as
    it is, and the administrator reads why."""
    bodies = [sound(each) for each in (6, 7, 8)]
    chain.mount_starter(package(tmp_path / "one", bodies))
    until(lambda: current(chain) == "3")
    party = new_party(owner)
    pressed = owner.ask("POST", f"{PARTIES}/{party}/starter")
    assert (pressed.status, said(pressed)) == (200, {"added": 3, "lacked": 0})
    listed = tracks(owner, party)
    assert [(each["title"], each["verdict"]) for each in listed] == [
        ("Probe 1", "ok"),
        ("Probe 2", "ok"),
        ("Probe 3", "ok"),
    ]
    assert read(chain, links(chain, party)) == bodies
    assert warnings(chain) == []

    chain.mount_starter(package(tmp_path / "two", bodies[:1], license_name=""))
    until(lambda: any("01.wav: no license" in each for each in warnings(chain)))
    assert current(chain) == "3"
    assert owner.ask("DELETE", f"{PARTIES}/{party}").status == 204
    for service in ("app", "worker"):
        assert "X-Amz-Signature" not in chain.log(service)


def test_probe_MX_18_the_set_comes_back_after_a_wipe(
    chain: Chain, owner: Browser, tmp_path: Path
) -> None:
    """The storage of a server made anew: after the start the set is in its place, and
    whoever took it before reads the same tracks."""
    bodies = [sound(each) for each in (9, 10)]
    chain.mount_starter(package(tmp_path / "set", bodies))
    until(lambda: current(chain) == "2")
    party = new_party(owner)
    assert owner.ask("POST", f"{PARTIES}/{party}/starter").status == 200
    made = links(chain, party)
    assert read(chain, made) == bodies
    chain.kill_worker()
    chain.wipe_storage()
    until(lambda: chain.ask("GET", made[0]).status == 404)
    chain.start_worker()
    until(lambda: read(chain, made) == bodies)
    assert owner.ask("DELETE", f"{PARTIES}/{party}").status == 204


def test_no_package_is_told_of_calmly(chain: Chain, owner: Browser) -> None:
    chain.mount_starter(None)
    until(lambda: current(chain) == "0")
    until(lambda: len(warnings(chain)) == 1)
    assert "no starter set" in warnings(chain)[0]


def test_the_machine_checks_a_set_in_the_image(
    backend_runtime: str, tmp_path: Path
) -> None:
    """As the machine does: no network, no rights, the package bound read-only -- and
    ``ffmpeg`` can be shut in there too."""

    def validate(at: Path) -> tuple[int, str]:
        run = ("run", "--rm", "--label", LABEL, "--network", "none", "--cap-drop")
        bound = f"type=bind,source={at},target=/srv/starter,readonly"
        command = (backend_runtime, "validate-starter", "/srv/starter")
        done = docker(*run, "ALL", "--mount", bound, "--", *command, check=False)
        return done.returncode, done.stdout + done.stderr

    good = package(tmp_path / "good", [sound(6)])
    assert validate(good) == (0, "validate-starter: ok, 1 track(s)\n")
    code, text = validate(package(tmp_path / "bad", [sound(6)], license_name=""))
    assert code == 1
    assert "validate-starter: 01.wav: no license\n" in text
