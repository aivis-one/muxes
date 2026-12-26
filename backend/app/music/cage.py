"""The launcher of ``ffmpeg``: ``python -I -S cage.py <parent> [writes=<bytes>]
<command...>``.

A track is somebody's file, and a decoder is where such a file does harm. Compose
has no limits to give (the machine takes none), so the process takes them on itself,
for good, and only then becomes ``ffmpeg``:

- it dies with ``parent``, whatever ends that;
- it has no rights of root, whoever runs it, and can gain none; it gives way to
  everybody (``nice``);
- so much of memory, of the processor and of open files; not a byte to a file, but where
  ``writes=`` says how many: a file it was given open, for it can open none of its own
  that anybody will find;
- **nobody's memory** and nobody's environment, where the secrets are: neither the
  parent's, nor of the ``ffmpeg`` beside it, nor of the healthcheck, a process of its
  own every ten seconds with every secret of the container. ``/proc`` is read as any
  file, and seccomp sees no names: it is Landlock that lets a process look into those
  alone that are as shut as it is. The worker hides itself besides (``hide``);
- it can stop nobody: the calls that send a signal are refused, those that have the
  kernel send one of its choice when a file is ready (``fcntl``), and those that take
  another's memory by its number. Limits, processors and priority it changes for itself
  alone; how the processor and the disk are shared, not at all. What is left: who goes
  first when the server has no memory left. That is a file of ``/proc``, and it may
  write the one of an ``ffmpeg`` beside and of the healthcheck, which are not hidden;
- **no network**: the calls that make a socket, and ``io_uring``, which makes one
  without them, are refused by the kernel (seccomp). A number of a call means
  itself on one architecture alone: on any other nothing is run at all.

Whatever of it cannot be done ends the process with ``NO_CAGE``: a file is never
decoded without it, and the last line it writes names the layer (``SAYS``). ``check`` in
place of a command tries them from inside.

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
SAYS = "no cage: "

MEMORY = 2**30
CPU_S = 300
FILES = 64

_PR_SET_PDEATHSIG = 1
_PR_GET_DUMPABLE = 3
_PR_SET_DUMPABLE = 4
_PR_SET_SECCOMP = 22
_PR_SET_NO_NEW_PRIVS = 38
_MODE_FILTER = 2

_ARCH_X86_64 = 0xC000003E
REFUSED = {
    "socket": 41,
    "socketpair": 53,
    "io_uring_setup": 425,
    "kill": 62,
    "tkill": 200,
    "tgkill": 234,
    "rt_sigqueueinfo": 129,
    "rt_tgsigqueueinfo": 297,
    "pidfd_send_signal": 424,
    "ptrace": 101,
    "process_vm_readv": 310,
    "process_vm_writev": 311,
    "pidfd_getfd": 438,
    "sched_setparam": 142,
    "sched_setscheduler": 144,
    "ioprio_set": 251,
    "sched_setattr": 314,
}
OF_ITSELF = {
    # which of the arguments have to be 0. The model gives its thread to processors.
    "prlimit64": (302, (0,)),  # the process
    "sched_setaffinity": (203, (0,)),  # the thread
    # what is meant, PRIO_PROCESS; and whose. Of a group or of a person 0 means all of
    # theirs, the parent among them.
    "setpriority": (141, (0, 1)),
}
_FCNTL = 72
OWNERS = {"F_SETOWN": 8, "F_SETSIG": 10, "F_SETOWN_EX": 15}
"""Commands of ``fcntl``: who is told that a file is ready, and by which signal."""
WRITES = "writes="

_X32 = 0x40000000  # the same calls once more, for programs of 32-bit pointers

_LOAD, _EQUAL, _AT_LEAST, _RETURN = 0x20, 0x15, 0x35, 0x06
_ALLOW, _REFUSE = 0x7FFF0000, 0x00050000 | 1  # EPERM

_CAPSET, _CAPSET_VERSION = 126, 0x20080522
_LANDLOCK_CREATE_RULESET, _LANDLOCK_RESTRICT_SELF = 444, 446
# A set of rules must be of something. No program of ours makes a device, and it could
# not; what is wanted is that whoever is under rules looks into nobody who is not.
_LANDLOCK_MAKE_BLOCK = 1 << 11


type _Line = tuple[int, int, int, int]

_NO: _Line = (_RETURN, 0, 0, _REFUSE)
_YES: _Line = (_RETURN, 0, 0, _ALLOW)


def _argument(which: int) -> _Line:
    """Its lower half, all that the kernel takes of a number of a process, of a thread
    or of a command."""
    return (_LOAD, 0, 0, 16 + 8 * which)


def _when(call: int, *then: _Line) -> list[_Line]:
    """``then`` is run for this call alone, and ends with an answer: past it the number
    of the call would be there no more."""
    return [(_EQUAL, 0, len(then), call), *then]


def _filter() -> bytes:
    """The program the kernel runs on every call: the architecture, then the number,
    then the arguments of some. A jump counts the lines it passes, and none leaves its
    own block: a call more or less moves no other."""
    lines = [
        (_LOAD, 0, 0, 4),
        (_EQUAL, 1, 0, _ARCH_X86_64),
        _NO,
        (_LOAD, 0, 0, 0),
        (_AT_LEAST, 0, 1, _X32),
        _NO,
    ]
    for call in REFUSED.values():
        lines += _when(call, _NO)
    for call, zeros in OF_ITSELF.values():
        asked = [
            line
            for which in zeros
            for line in (_argument(which), (_EQUAL, 1, 0, 0), _NO)
        ]
        lines += _when(call, *asked, _YES)
    asked = [line for each in OWNERS.values() for line in _when(each, _NO)]
    lines += _when(_FCNTL, _argument(1), *asked, _YES)
    lines.append(_YES)
    return b"".join(struct.pack("HBBI", *line) for line in lines)


class NotShutError(Exception):
    """A layer that is not there: its name, and why."""


def _prctl(layer: str, *args: object) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(*args, *(0,) * (5 - len(args))) != 0:
        raise NotShutError(f"{layer}: {os.strerror(ctypes.get_errno())}")


def _rights() -> None:
    """The image has no root, but the kernel shows root what Landlock would not."""
    libc = ctypes.CDLL(None, use_errno=True)
    whom = ctypes.create_string_buffer(struct.pack("Ii", _CAPSET_VERSION, 0), 8)
    if libc.syscall(_CAPSET, whom, ctypes.create_string_buffer(24)) != 0:
        raise NotShutError(f"rights of root: {os.strerror(ctypes.get_errno())}")


def _landlock() -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    rules = ctypes.create_string_buffer(struct.pack("Q", _LANDLOCK_MAKE_BLOCK), 8)
    held = libc.syscall(_LANDLOCK_CREATE_RULESET, rules, ctypes.c_size_t(8), 0)
    if held < 0 or libc.syscall(_LANDLOCK_RESTRICT_SELF, held, 0) != 0:
        raise NotShutError(f"landlock: {os.strerror(ctypes.get_errno())}")
    os.close(held)


def hide() -> None:
    """Nobody but root looks into this process from now on, however it is shut itself.
    A program begun by it is not hidden: that is why it is not enough."""
    _prctl("dumpable", _PR_SET_DUMPABLE, 0)


def is_hidden() -> bool:
    return bool(ctypes.CDLL(None).prctl(_PR_GET_DUMPABLE, 0, 0, 0, 0) == 0)


def _known() -> None:
    if platform.machine() != "x86_64":
        raise NotShutError(f"seccomp: no numbers for {platform.machine()}")


def refuse() -> None:
    """The calls of ``REFUSED``, those of ``OF_ITSELF`` about anybody else and the
    commands of ``OWNERS`` end with an error from now on, for good: no network, and
    nobody is stopped, held back or looked into."""
    _known()
    lines = _filter()
    held = ctypes.create_string_buffer(lines, len(lines))
    program = struct.pack("HxxxxxxP", len(lines) // 8, ctypes.addressof(held))
    _prctl("no new rights", _PR_SET_NO_NEW_PRIVS, 1)
    _prctl("seccomp", _PR_SET_SECCOMP, _MODE_FILTER, program)


def shut(parent: int, writes: int = 0) -> None:
    """Everything above, for this process and whatever it becomes."""
    _known()  # the numbers of the calls below are of that architecture alone
    _prctl("death with the parent", _PR_SET_PDEATHSIG, int(signal.SIGKILL))
    if os.getppid() != parent:
        raise NotShutError("death with the parent: it is gone")
    os.nice(19 - os.nice(0))
    for what, most in (
        (resource.RLIMIT_AS, MEMORY),
        (resource.RLIMIT_CPU, CPU_S),
        (resource.RLIMIT_NOFILE, FILES),
        (resource.RLIMIT_FSIZE, writes),
        (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(what, (most, most))
    _prctl("no new rights", _PR_SET_NO_NEW_PRIVS, 1)
    _rights()
    _landlock()
    refuse()


def tried(parent: int) -> None:
    """From inside: the network, and the parent as a file of ``/proc``."""
    try:
        socket.socket().close()
    except PermissionError:
        pass
    else:
        raise NotShutError("seccomp: a socket is made")
    for name, how in (("environ", os.O_RDONLY), ("mem", os.O_RDWR)):
        try:
            os.close(os.open(f"/proc/{parent}/{name}", how))
        except PermissionError:
            continue
        raise NotShutError(f"landlock: {name} of the parent is open")


def main(parent: str, *command: str) -> int:
    writes = 0
    if command[0].startswith(WRITES):
        writes, command = int(command[0].removeprefix(WRITES)), command[1:]
    try:
        shut(int(parent), writes)
        if command == ("check",):
            tried(int(parent))
            return 0
        os.execv(command[0], command)  # noqa: S606 -- its own arguments, no shell
    except (NotShutError, OSError) as error:
        print(f"{SAYS}{error}", file=sys.stderr)
        return NO_CAGE


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
