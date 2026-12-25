"""The launcher of ``ffmpeg``: ``python -I -S cage.py <parent> <command...>``.

A track is somebody's file, and a decoder is where such a file does harm. Compose
has no limits to give (the machine takes none), so the process takes them on itself,
for good, and only then becomes ``ffmpeg``:

- it dies with ``parent``, whatever ends that;
- it can gain no rights, and gives way to everybody (``nice``);
- so much of memory, of the processor and of open files; not a byte to a file;
- **no network**: the calls that make a socket, and ``io_uring``, which makes one
  without them, are refused by the kernel (seccomp). A number of a call means
  itself on one architecture alone: on any other nothing is run at all.

Whatever of it cannot be done ends the process with ``NO_CAGE``: a file is never
decoded without it. ``check`` in place of a command says that it holds.

Nothing of the product is imported: ``-I -S`` start it in some 10 ms.
"""

import ctypes
import os
import platform
import resource
import signal
import socket
import struct
import sys

NO_CAGE = 97

MEMORY = 2**30
CPU_S = 300
FILES = 64

_PR_SET_PDEATHSIG = 1
_PR_SET_SECCOMP = 22
_PR_SET_NO_NEW_PRIVS = 38
_MODE_FILTER = 2

_ARCH_X86_64 = 0xC000003E
_SOCKET, _SOCKETPAIR, _IO_URING_SETUP = 41, 53, 425
_X32 = 0x40000000  # the same calls once more, for programs of 32-bit pointers

_LOAD, _EQUAL, _AT_LEAST, _RETURN = 0x20, 0x15, 0x35, 0x06
_ALLOW, _REFUSE = 0x7FFF0000, 0x00050000 | 1  # EPERM


def _filter() -> bytes:
    """The program the kernel runs on every call: the architecture, then the
    number. A jump counts the lines it passes."""
    lines = (
        (_LOAD, 0, 0, 4),
        (_EQUAL, 0, 6, _ARCH_X86_64),
        (_LOAD, 0, 0, 0),
        (_AT_LEAST, 4, 0, _X32),
        (_EQUAL, 3, 0, _SOCKET),
        (_EQUAL, 2, 0, _SOCKETPAIR),
        (_EQUAL, 1, 0, _IO_URING_SETUP),
        (_RETURN, 0, 0, _ALLOW),
        (_RETURN, 0, 0, _REFUSE),
    )
    return b"".join(struct.pack("HBBI", *line) for line in lines)


def _prctl(*args: object) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(*args, *(0,) * (5 - len(args))) != 0:
        raise OSError(ctypes.get_errno(), "prctl")


def shut(parent: int) -> None:
    """Everything above, for this process and whatever it becomes."""
    if platform.machine() != "x86_64":
        raise OSError(f"no cage for {platform.machine()}")
    _prctl(_PR_SET_PDEATHSIG, int(signal.SIGKILL))
    if os.getppid() != parent:
        raise OSError("the parent is gone")
    os.nice(19 - os.nice(0))
    for what, most in (
        (resource.RLIMIT_AS, MEMORY),
        (resource.RLIMIT_CPU, CPU_S),
        (resource.RLIMIT_NOFILE, FILES),
        (resource.RLIMIT_FSIZE, 0),
        (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(what, (most, most))
    lines = _filter()
    held = ctypes.create_string_buffer(lines, len(lines))
    program = struct.pack("HxxxxxxP", len(lines) // 8, ctypes.addressof(held))
    _prctl(_PR_SET_NO_NEW_PRIVS, 1)
    _prctl(_PR_SET_SECCOMP, _MODE_FILTER, program)


def holds() -> bool:
    """Is the network shut."""
    try:
        socket.socket().close()
    except PermissionError:
        return True
    return False


def main(parent: str, *command: str) -> int:
    try:
        shut(int(parent))
        if command == ("check",):
            return 0 if holds() else NO_CAGE
        os.execv(command[0], command)  # noqa: S606 -- its own arguments, no shell
    except OSError as error:
        print(f"no cage: {error.strerror or error}", file=sys.stderr)
        return NO_CAGE


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
