"""The sound of a file out of the cage, into the model's process, and back a grid."""

import asyncio
import contextlib
import json
import os
import signal
import sys
from asyncio.subprocess import DEVNULL, PIPE, Process
from pathlib import Path
from typing import BinaryIO

from app.grid.beats import RATE, NoModelError
from app.grid.child import NO_MODEL, SAYS, SECONDS_MOST
from app.grid.judge import Fields
from app.music import cage
from app.music.kinds import NoMusic, kind_of
from app.music.measure import NoCageError, caged, from_its_beginning, reading

ROOT = Path(__file__).resolve().parent.parent.parent
_ANSWER_MOST = 2**20


class NotMeasuredError(Exception):
    """This track got no answer; another may."""

    log_text = True


async def _child(model: Path, *what: str, stdin: int) -> Process:
    return await asyncio.create_subprocess_exec(
        *(sys.executable, "-m", "app.grid.child", str(model), str(os.getpid()), *what),
        cwd=ROOT,
        stdin=stdin,
        stdout=PIPE,
        stderr=PIPE,
        # numpy's own threads, which nothing here gains by.
        env={"PYTHONDONTWRITEBYTECODE": "1", "OPENBLAS_NUM_THREADS": "1"},
        start_new_session=True,
    )


async def _over(process: Process) -> None:
    """All its group is killed, whatever it was at, and waited for."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    await process.wait()


def _why(said: bytes) -> str:
    """The reason among all that was written to the errors."""
    for line in said.decode(errors="replace").splitlines():
        if line.startswith(SAYS):
            return line.removeprefix(SAYS)[:200]
    return "the model does not work, and does not say why"


async def _answer(process: Process) -> bytes:
    out, said = await process.communicate()
    if process.returncode == NO_MODEL:
        raise NoModelError(_why(said))
    if process.returncode != 0:
        raise NotMeasuredError(f"the model's process ended with {process.returncode}")
    return out[:_ANSWER_MOST]


async def try_out(model: Path, within: float) -> None:
    """``NoModelError`` -- it does not work here."""
    process = await _child(model, "try-out", stdin=DEVNULL)
    try:
        async with asyncio.timeout(within):
            await _answer(process)
    except NotMeasuredError as error:
        raise NoModelError(str(error)) from error
    except TimeoutError:
        raise NoModelError("the model does not answer in time") from None
    finally:
        await _over(process)


async def listen(file: BinaryIO, model: Path, within: float) -> Fields:
    """The grid of the music in ``file``, a file of the system."""
    kind = await asyncio.to_thread(kind_of, file)
    if isinstance(kind, NoMusic):
        raise NotMeasuredError("the file is no music")
    fd = from_its_beginning(file)
    command = (
        *reading(kind, fd),
        *("-t", str(SECONDS_MOST), "-ac", "1", "-ar", str(RATE)),
        *("-f", "f32le", "pipe:1"),
    )
    reads, writes = os.pipe()
    begun: list[Process] = []
    try:
        try:
            begun.append(child := await _child(model, stdin=reads))
            player = await asyncio.create_subprocess_exec(
                *caged(*command),
                stdin=DEVNULL,
                stdout=writes,
                stderr=DEVNULL,
                env={},
                pass_fds=(fd,),
                start_new_session=True,
            )
            begun.append(player)
        finally:
            # The two ends are of the two: else neither hears that the other ended.
            os.close(reads)
            os.close(writes)
        async with asyncio.timeout(within):
            out = await _answer(child)
            code = await player.wait()
    except TimeoutError:
        raise NotMeasuredError("it takes too long") from None
    finally:
        for process in begun:
            await _over(process)
    if code == cage.NO_CAGE:
        raise NoCageError("the cage of ffmpeg does not hold")
    if code != 0:
        raise NotMeasuredError("ffmpeg does not play it")
    found = json.loads(out)
    if not isinstance(found, dict):
        raise NotMeasuredError("the answer is no grid")
    return found
