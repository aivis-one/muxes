#!/usr/bin/env python
"""``validate-starter <dir>``: a starter set checked before it is given to a server.

The machine runs it in the image of ``worker`` (primer.yaml ``packages.starter``), and
whoever makes a set runs it by the button ``starter`` of GitHub (README). Every problem
is printed with its file; any problem is exit 1."""

import asyncio
import sys
from pathlib import Path

from app.music.measure import NoCageError
from app.starter.package import Problem, listen, read


async def _heard(directory: Path) -> tuple[int, list[str]]:
    """How many tracks are good, and what is wrong with the set."""
    entries, problems = read(directory)
    shown = [each.shown for each in problems]
    good = 0
    for entry in entries:
        heard = await listen(entry)
        if isinstance(heard, Problem):
            shown.append(heard.shown)
        else:
            good += 1
    return good, shown


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: validate-starter <dir>", file=sys.stderr)
        return 2
    try:
        good, problems = asyncio.run(_heard(Path(argv[0])))
    except NoCageError as error:
        print(f"validate-starter: nothing is measured here: {error}", file=sys.stderr)
        return 1
    for problem in problems:
        print(f"validate-starter: {problem}")
    if problems:
        print(f"validate-starter: refused, {len(problems)} problem(s)")
        return 1
    print(f"validate-starter: ok, {good} track(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
