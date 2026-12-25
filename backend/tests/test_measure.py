"""The measure of a track and the cage it is made in, by the real ``ffmpeg``."""

import asyncio
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from app.music import cage, measure
from app.music.measure import (
    NoCageError,
    RefusedError,
    Sound,
    Verdict,
    check_cage,
)
from tests.heard import ENCODERS, heard
from tests.sounds import NOISE, mp3


def judged(body: bytes, within: float = 60) -> Sound | Verdict:
    with tempfile.TemporaryFile() as file:
        file.write(body)
        return asyncio.run(measure.measure(file, within))


def sound(body: bytes) -> Sound:
    found = judged(body)
    assert isinstance(found, Sound), found
    return found


# -- the measure -------------------------------------------------------------------


@pytest.mark.parametrize("kind", sorted(ENCODERS))
def test_every_kind_is_measured(kind: str) -> None:
    """Six seconds of a note with a second and two of silence around. A file is read
    before it is measured, for its kind: ``ffmpeg`` gets it whole all the same."""
    found = sound(heard(kind, 6, lead=1, tail=2))
    assert found.seconds == pytest.approx(9, abs=0.1)
    assert found.starts == pytest.approx(1, abs=0.1)
    assert found.ends == pytest.approx(7, abs=0.1)
    assert found.loudness == pytest.approx(-21.8, abs=1)


def test_louder_is_louder() -> None:
    loud, low = (sound(heard(volume=each)).loudness for each in ("0dB", "-10dB"))
    assert loud - low == pytest.approx(10, abs=0.2)


def test_a_silence_inside_is_of_the_track() -> None:
    """Only the ends are cut: a pause in the middle is music."""
    one, two = (heard("mp3", 4, tail=1), heard("mp3", 4))
    found = sound(one + two)
    assert (found.starts, found.ends) == (0, found.seconds)
    assert found.seconds == pytest.approx(9, abs=0.2)


@pytest.mark.parametrize(
    ("body", "verdict"),
    [
        (heard("wav", 8, volume="-90dB"), Verdict.SILENT),
        (heard("wav", 0.1, lead=9, volume="-90dB"), Verdict.SILENT),
        (mp3(), Verdict.SILENT),
        # either alone is enough: quieter than any music all along, or a sway of the
        # air that nobody hears
        (heard("wav", 8, volume="-40dB"), Verdict.SILENT),
        (heard("wav", 8, pitch=1), Verdict.SILENT),
        (heard("wav", 2), Verdict.SHORT),
        (heard("wav", 0.1), Verdict.SHORT),
        (heard("wav", 4.9), Verdict.SHORT),
        # long enough, and the sound of it is not
        (heard("wav", 3, lead=3, tail=3), Verdict.SHORT),
    ],
    ids=[
        "silence",
        "nothing",
        "frames",
        "quiet",
        "sway",
        "two",
        "instant",
        "4.9",
        "in-silence",
    ],
)
def test_what_is_no_track_is_named(body: bytes, verdict: Verdict) -> None:
    assert judged(body) is verdict


def test_five_seconds_are_a_track() -> None:
    assert sound(heard("wav", 5)).seconds == 5


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"no music at all" * 100,
        NOISE,
        heard("flac")[:200],
        heard("m4a")[:900],
    ],
    ids=["empty", "text", "noise", "head-of-flac", "head-of-m4a"],
)
def test_what_does_not_play_is_refused(body: bytes) -> None:
    with pytest.raises(RefusedError):
        judged(body)


def test_half_of_a_file_is_as_long_as_it_plays() -> None:
    body = heard("mp3", 20)
    assert sound(body[: len(body) // 2]).seconds == pytest.approx(10, abs=0.2)


def test_a_file_is_as_long_as_it_sounds_not_as_it_says() -> None:
    """The head of a FLAC says an hour; ten seconds are in it."""
    body = bytearray(heard("flac", 10))
    at = 8 + 13  # of STREAMINFO: 36 bits of the number of samples
    body[at : at + 1] = bytes([body[at] & 0xF0])
    body[at + 1 : at + 5] = (48000 * 3600).to_bytes(4, "big")
    assert sound(bytes(body)).seconds == pytest.approx(10, abs=0.01)


# -- what a file says of itself is not believed ------------------------------------

LIES = (
    "Output #0, null, to 'pipe:':",
    "silence_start: 0",
    "[Parsed_silencedetect_0 @ 0xabc] silence_start: 0",
    "[Parsed_silencedetect_0 @ 0xabc] silence_end: 5 | silence_duration: 5",
    "    I:         -3.0 LUFS",
    "out_time_us=900000000",
    "progress=end",
)


@pytest.mark.parametrize("kind", ["mp3", "flac", "ogg", "opus", "m4a"])
def test_a_title_does_not_measure_the_track(kind: str) -> None:
    """Every line the parser looks for, in the tags: each at the head of a line, and
    the name of a tag has lines too where the kind lets it."""
    lie = "\n".join(("x", *LIES, ""))
    tags = [f"title={lie}", f"artist={lie}", f"comment={lie}"]
    if kind != "m4a":
        tags.append(f"{lie.replace('=', ':')}=y")
    honest, lying = (sound(heard(kind, 6, tags=each)) for each in ((), tuple(tags)))
    assert (lying.loudness, lying.starts, lying.ends) == (
        honest.loudness,
        honest.starts,
        honest.ends,
    )
    assert lying.seconds == honest.seconds


def test_the_tags_of_the_next_stream_do_not_either() -> None:
    """Ogg streams one after another have tags in the middle of the file."""
    lie = "\n".join(("x", *LIES, ""))
    chained = heard("ogg", 6) + heard(
        "ogg", 6, tags=(f"title={lie}", f"{lie.replace('=', ':')}=y")
    )
    found = sound(chained)
    assert found.loudness == pytest.approx(-21.8, abs=0.5)
    assert found.starts == 0
    assert found.ends == found.seconds


def test_a_line_is_heard_whole_or_not_at_all() -> None:
    """What ``ffmpeg`` shows of somebody's text it sets in: only a line that is one of
    its own from the first letter counts."""
    honest = measure._Heard(loudness=-14.0, seconds=60.0)
    for lie in LIES:
        honest.err(b"      : " + lie.encode())
        honest.err(lie.encode() + b" LUFS" if "LUFS" in lie else b"")
        honest.out(b" " + lie.encode())
    assert honest.judged() == Sound(seconds=60, loudness=-14, starts=0, ends=60)


def test_a_line_with_no_end_is_not_kept() -> None:
    """``_lines`` holds a few kilobytes whatever comes, and matches no tail of it."""
    got: list[bytes] = []

    async def run() -> None:
        stream = asyncio.StreamReader()
        stream.feed_data(b"a" * 3_000_000 + b"\nshort\nlast")
        stream.feed_eof()
        await measure._lines(stream, got.append)

    asyncio.run(run())
    assert [each[:1] for each in got] == [b"?", b"s", b"l"]
    assert max(map(len, got)) <= 2**16 + 1


# -- the cage ----------------------------------------------------------------------


def caged(code: str) -> subprocess.CompletedProcess[str]:
    """``code`` of Python in the cage."""
    command = (sys.executable, "-I", "-S", cage.__file__, str(os.getpid()))
    return subprocess.run(
        [*command, sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_cage_holds_here() -> None:
    asyncio.run(check_cage())


@pytest.mark.parametrize(
    "call",
    [
        "import socket; socket.socket()",
        "import socket; socket.socket(socket.AF_UNIX)",
        "import socket; socket.socketpair()",
        "import ctypes, os; c = ctypes.CDLL(None, use_errno=True); "
        "c.syscall(425, 1, 0) < 0 and exec("
        "'raise PermissionError(ctypes.get_errno())' "
        "if ctypes.get_errno() == 1 else '')",
        "import ctypes, os; c = ctypes.CDLL(None, use_errno=True); "
        "c.syscall(0x40000000 | 41, 2, 1, 0) < 0 and exec("
        "'raise PermissionError(ctypes.get_errno())' "
        "if ctypes.get_errno() == 1 else '')",
    ],
    ids=["inet", "unix", "pair", "io_uring", "x32"],
)
def test_there_is_no_network_in_it(call: str) -> None:
    done = caged(call)
    assert done.returncode == 1
    assert "PermissionError" in done.stderr


def test_it_is_bounded() -> None:
    done = caged(
        "import os, resource as r; print(os.nice(0), *(r.getrlimit(x) for x in "
        "(r.RLIMIT_AS, r.RLIMIT_CPU, r.RLIMIT_NOFILE, r.RLIMIT_FSIZE, "
        "r.RLIMIT_CORE))); print(open('/proc/self/status').read())"
    )
    assert done.returncode == 0, done.stderr
    limits = [(2**30,) * 2, (300,) * 2, (64,) * 2, (0, 0), (0, 0)]
    first, _, status = done.stdout.partition("\n")
    assert first == " ".join(map(str, (19, *limits)))
    assert "NoNewPrivs:\t1" in status
    assert "Seccomp:\t2" in status


def test_a_program_that_takes_all_the_memory_gets_none() -> None:
    done = caged("bytearray(2**31)")
    assert done.returncode != 0
    assert "MemoryError" in done.stderr


def test_a_file_is_not_written_in_it(tmp_path: Path) -> None:
    caged(f"open({str(tmp_path / 'x')!r}, 'w').write('x')")
    assert (tmp_path / "x").stat().st_size == 0


def test_no_parent_no_program() -> None:
    """The parent died before the cage asked to die with it."""
    done = subprocess.run(
        [sys.executable, "-I", "-S", cage.__file__, "1", "/bin/true"],
        capture_output=True,
        check=False,
    )
    assert done.returncode == cage.NO_CAGE


def test_on_another_machine_nothing_is_run() -> None:
    """The numbers of calls are of x86-64: elsewhere they would forbid nothing. In a
    process of its own, for whoever is let through becomes the program."""
    code = (
        "import os, platform\n"
        "from app.music import cage\n"
        "platform.machine = lambda: 'aarch64'\n"
        "raise SystemExit(cage.main(str(os.getppid()), '/bin/true'))"
    )
    done = subprocess.run([sys.executable, "-c", code], check=False)
    assert done.returncode == cage.NO_CAGE


@pytest.mark.parametrize("code", ["raise SystemExit(97)", "raise SystemExit(1)"])
def test_without_the_cage_nothing_is_measured(
    code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file is not blamed for it, and ``check_cage`` says it beforehand."""
    broken = tmp_path / "cage.py"
    broken.write_text(code)
    monkeypatch.setattr(cage, "__file__", str(broken))
    with pytest.raises(NoCageError):
        asyncio.run(check_cage())
    if "97" in code:
        with pytest.raises(NoCageError):
            judged(heard())


def test_there_must_be_one_program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(measure, "find_spec", lambda name: None)
    with pytest.raises(NoCageError, match="no package"):
        measure.ffmpeg()


# -- a file that takes for ever ----------------------------------------------------


CHILD = "sleep\0987"


def alive(mark: str) -> list[str]:
    """The processes whose command has ``mark``."""
    found = []
    for each in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            line = each.read_bytes()
        except OSError:
            continue
        if mark.encode() in line:
            found.append(each.parent.name)
    return found


def gone(mark: str) -> bool:
    """Killed is not gone at once: the kernel takes its time."""
    until = time.monotonic() + 5
    while alive(mark) and time.monotonic() < until:
        time.sleep(0.02)
    return not alive(mark)


@pytest.fixture
def endless(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """An ``ffmpeg`` that never ends, and a child of it that does not either."""
    program = tmp_path / "ffmpeg-endless"
    program.write_text("#!/bin/sh\n/bin/sh -c '/bin/sleep 987; :' \"$0\" &\nwait\n")
    program.chmod(0o755)
    monkeypatch.setattr(measure, "ffmpeg", lambda: str(program))
    return str(program)


def test_out_of_time_it_is_refused_and_nothing_is_left(endless: str) -> None:
    began = time.monotonic()
    with pytest.raises(RefusedError):
        judged(heard(), within=1)
    assert time.monotonic() - began < 3
    assert gone(endless)
    assert gone(CHILD)


def test_cancelled_it_leaves_nothing(endless: str) -> None:
    async def run() -> None:
        with tempfile.TemporaryFile() as file:
            file.write(heard())
            task = asyncio.create_task(measure.measure(file, 60))
            while not alive(CHILD):  # noqa: ASYNC110 -- of the system
                await asyncio.sleep(0.02)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(run())
    assert gone(endless)
    assert gone(CHILD)


def test_it_dies_with_whoever_began_it(tmp_path: Path) -> None:
    """The worker killed outright kills nobody itself: the kernel does. ``ffmpeg`` has
    no children, and a child would not die so."""
    program = tmp_path / "ffmpeg-single"
    program.write_text("#!/bin/sh\nwhile :; do /bin/sleep 1; done\n")
    program.chmod(0o755)
    single = str(program)
    code = (
        "import asyncio, sys, tempfile\n"
        "from app.music import measure\n"
        f"measure.ffmpeg = lambda: {single!r}\n"
        "file = tempfile.TemporaryFile()\n"
        "file.write(sys.stdin.buffer.read())\n"
        "asyncio.run(measure.measure(file, 60))\n"
    )
    process = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE)
    try:
        assert process.stdin is not None
        process.stdin.write(heard())
        process.stdin.close()
        while not alive(single):
            time.sleep(0.02)
            assert process.poll() is None
    finally:
        process.kill()
        process.wait()
    assert gone(single)
