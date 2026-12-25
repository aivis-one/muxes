"""The cage of ``ffmpeg`` from inside: it reads nobody's memory and nobody's
environment, where the secrets are, and stops nobody; and what is told where a layer of
it is not there."""

import asyncio
import ctypes
import errno
import os
import signal
import subprocess
import sys
import textwrap
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.music import cage, measure
from app.music.measure import NoCageError, check_cage
from tests.s3_double import s3_double
from tests.test_measure import caged
from tests.test_worker import alone, events, until, worker
from tests.working import party, track

__all__ = ["alone"]

SECRET = "invented-secret-of-a-neighbour"  # noqa: S105

LOOK = """
import os
for name, how in (("environ", os.O_RDONLY), ("mem", os.O_RDWR), ("maps", os.O_RDONLY)):
    try:
        file = os.open("/proc/{0}/" + name, how)
        print(name, os.read(file, 4096) if name == "environ" else "open")
    except OSError as error:
        print(name, type(error).__name__)
"""
# Ubuntu has a fence of its own (Yama): only an ancestor opens another's memory. It
# would hold where the cage does not, so whoever is looked into here opens it for all;
# a kernel without Yama has no such call.
OPEN = "import ctypes; ctypes.CDLL(None).prctl(0x59616D61, ctypes.c_ulong(-1), 0, 0, 0)"
SHUT = "environ PermissionError\nmem PermissionError\nmaps PermissionError\n"


@pytest.fixture
def looked_into() -> Iterator[None]:
    """The parent of the cage is these tests themselves."""
    libc = ctypes.CDLL(None)
    libc.prctl(0x59616D61, ctypes.c_ulong(-1), 0, 0, 0)
    yield
    libc.prctl(0x59616D61, 0, 0, 0, 0)


@pytest.fixture
def neighbour() -> Iterator[int]:
    """A process beside, as the healthcheck is: of the same person, with a secret."""
    beside = subprocess.Popen(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            f"{OPEN}; import time; print(flush=True); time.sleep(60)",
        ],
        env={"SECRET": SECRET},
        stdout=subprocess.PIPE,
    )
    assert beside.stdout is not None
    beside.stdout.readline()
    yield beside.pid
    beside.kill()
    beside.wait()


@pytest.mark.usefixtures("looked_into")
def test_nobody_is_read_from_it(neighbour: int) -> None:
    """Neither the one beside nor the parent; and with no cage the first is read, so
    there is what to read."""
    look = LOOK.format(neighbour)
    free = subprocess.run(
        [sys.executable, "-I", "-c", look], capture_output=True, text=True, check=True
    )
    assert SECRET in free.stdout
    assert free.stdout.endswith("\nmem open\nmaps open\n")
    done = caged(look)
    assert (done.stdout, done.returncode) == (SHUT, 0), done.stderr
    assert caged(LOOK.format(os.getpid())).stdout == SHUT


def test_another_cage_is_not_read_from_it() -> None:
    """Two tracks are measured at once, and are of two persons."""
    command = (sys.executable, "-I", "-S", cage.__file__, str(os.getpid()))
    wait = f"{OPEN}; import time; print(flush=True); time.sleep(60)"
    one = subprocess.Popen(
        [*command, sys.executable, "-I", "-S", "-c", wait], stdout=subprocess.PIPE
    )
    try:
        assert one.stdout is not None
        one.stdout.readline()
        assert caged(LOOK.format(one.pid)).stdout == SHUT
    finally:
        one.kill()
        one.wait()


# Written out here, not taken from the code.
CALLS = {
    "socket": 41,
    "socketpair": 53,
    "kill": 62,
    "ptrace": 101,
    "rt_sigqueueinfo": 129,
    "tkill": 200,
    "tgkill": 234,
    "rt_tgsigqueueinfo": 297,
    "process_vm_readv": 310,
    "process_vm_writev": 311,
    "pidfd_send_signal": 424,
    "io_uring_setup": 425,
    "pidfd_getfd": 438,
}


@pytest.mark.parametrize("name", sorted(CALLS))
def test_a_call_is_refused(name: str) -> None:
    """With arguments that mean nothing: no cage, and the kernel says something else."""
    code = (
        "import ctypes\n"
        "c = ctypes.CDLL(None, use_errno=True)\n"
        f"print(c.syscall({CALLS[name]}, -1, -1, 0, 0, 0, 0), ctypes.get_errno())"
    )
    assert caged(code).stdout.split() == ["-1", str(errno.EPERM)]


def test_the_calls_are_these() -> None:
    assert cage.REFUSED == CALLS


def test_it_stops_nobody(neighbour: int) -> None:
    done = caged(f"import os, signal; os.kill({neighbour}, signal.SIGKILL)")
    assert "PermissionError" in done.stderr
    os.kill(neighbour, 0)  # it is there


def test_it_has_no_rights_of_root() -> None:
    done = caged("print(open('/proc/self/status').read())")
    status = dict(
        line.split(":\t", 1) for line in done.stdout.splitlines() if ":\t" in line
    )
    assert {int(status[each], 16) for each in ("CapEff", "CapPrm")} == {0}


# -- a layer that is not there -----------------------------------------------------


LAYERS = {
    # the kernel has no such call; it has it, and it is switched off
    "landlock: Function not implemented": (
        "_LANDLOCK_RESTRICT_SELF = 444,",
        "_LANDLOCK_RESTRICT_SELF = 9999,",
    ),
    "landlock: environ of the parent is open": ("    _rights()\n    _landlock()\n", ""),
    "landlock: mem of the parent is open": (
        '    _rights()\n    _landlock()\n|("environ", os.O_RDONLY), ("mem", os.O_RDWR)',
        '|("mem", os.O_RDWR),',
    ),
    "seccomp: a socket is made": ('    "socket": 41,\n', ""),
    "seccomp: Invalid argument": ("_MODE_FILTER = 2", "_MODE_FILTER = 9"),
    "seccomp: no numbers for x86_64": ('!= "x86_64"', '== "x86_64"'),
    "no new rights: Invalid argument": ("NO_NEW_PRIVS = 38", "NO_NEW_PRIVS = 9999"),
    "rights of root: Invalid argument": ("0x20080522", "0x1"),
}


@pytest.mark.usefixtures("looked_into")
@pytest.mark.parametrize("says", sorted(LAYERS))
def test_the_layer_that_is_not_there_is_named(
    says: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = Path(cage.__file__).read_text(encoding="utf-8")
    old, new = LAYERS[says]
    for was, becomes in zip(old.split("|"), new.split("|"), strict=True):
        assert text.count(was) == 1, was
        text = text.replace(was, becomes)
    broken = tmp_path / "cage.py"
    broken.write_text(text, encoding="utf-8")
    monkeypatch.setattr(cage, "__file__", str(broken))
    with pytest.raises(NoCageError, match=f": {says}$"):
        asyncio.run(check_cage())


def test_what_a_file_makes_ffmpeg_write_names_no_layer() -> None:
    """The words are read where no program runs, and nowhere else."""
    heard = measure._Heard()
    heard.err(cage.SAYS.encode() + b"a lie")
    assert not hasattr(heard, "layer")


def test_the_worker_hides_itself(migrated_db: str, tmp_path: Path) -> None:
    """A worker that is not hidden measures nothing and says which layer it is; the
    rest of it goes on. One that is goes on measuring, its pulse and its end the same
    (``test_worker.py``)."""
    log = tmp_path / "log"
    with s3_double() as s3:
        track(migrated_db, s3, party(migrated_db), b"x")
        plant = "m.cage.hide = lambda: None"
        with worker(log, migrated_db, s3.url, plant) as running:
            until(lambda: "worker.started" in events(log))
            time.sleep(1)
            assert running.poll() is None
    assert s3.asked == []
    assert events(log)[0] == "worker.no_cage"
    assert "ffmpeg cannot be shut in: dumpable" in log.read_text()


def test_whoever_is_hidden_is_not_read_even_with_no_cage(tmp_path: Path) -> None:
    """As a person who is no root, for root reads everybody. The healthcheck looks at
    the file of the pulse, what is begun by it dies with it: both as before."""
    code = textwrap.dedent(
        f"""
        import ctypes, os, subprocess, sys
        from app.music import cage
        if os.geteuid() == 0:
            os.setgid(65534)
            os.setuid(65534)
            ctypes.CDLL(None).prctl(4, 1, 0, 0, 0)
        look = {LOOK!r}.format(os.getpid())
        for _ in range(2):
            print(cage.is_hidden(), flush=True)
            subprocess.run([sys.executable, "-I", "-S", "-c", look], check=True)
            cage.hide()
        """
    )
    done = subprocess.run(
        [sys.executable, "-c", code],
        env={"SECRET": SECRET, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=True,
    )
    before, after = done.stdout.split("True\n")
    assert before.startswith("False\n")
    assert SECRET in before
    assert after == SHUT


def test_a_hidden_worker_takes_its_program_with_it(tmp_path: Path) -> None:
    """``PR_SET_DUMPABLE`` changes nothing of the death with the parent."""
    code = (
        "import os, subprocess, sys, time\n"
        "from app.music import cage\n"
        "cage.hide()\n"
        "command = [sys.executable, '-I', '-S', cage.__file__, str(os.getpid())]\n"
        "sleep = [sys.executable, '-I', '-S', '-c', 'import time; time.sleep(60)']\n"
        "print(subprocess.Popen([*command, *sleep]).pid, flush=True)\n"
        "time.sleep(60)\n"
    )
    parent = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    assert parent.stdout is not None
    child = int(parent.stdout.readline())
    time.sleep(0.5)
    assert Path(f"/proc/{child}/cmdline").read_bytes()
    parent.send_signal(signal.SIGKILL)
    parent.wait()

    def gone() -> bool:
        try:
            return not Path(f"/proc/{child}/cmdline").read_bytes()
        except OSError:
            return True

    until(gone, 5)


def test_the_kernel_of_the_tests_has_landlock() -> None:
    """The pair of every refusal above: it is Landlock that is asked."""
    libc = ctypes.CDLL(None, use_errno=True)
    assert libc.syscall(444, None, 0, 1) >= 1
