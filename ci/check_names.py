# From inzoddwetrust/primer-panel@a8e18fe: ci/check_names.py
"""The name of the template the core was copied from is nowhere in the tree.

    python ci/check_names.py [<root>]     check, print every place
    python ci/check_names.py --selftest   planted names must be found

The name is looked for in the content and in the path of every file git tracks
(or would), as a part of any word, case aside. Two places may hold it, each in
its exact form and nothing wider (``ALLOWED``): a mark of origin,
``<owner>/<template>@<sha>``, and the repository of the brand CI checks the
core with. This file puts the name together from two parts, so it needs no
exemption of its own.
"""

import argparse
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

NAME = "bl" + "ank"
TEMPLATE = f"primer-{NAME}"

ORIGIN = re.compile(
    rf"(?<![\w./-])inzoddwetrust/{TEMPLATE}@[0-9a-f]{{7,40}}(?![\w-])", re.ASCII
)
BRAND = re.compile(rf"(?<![\w-]){TEMPLATE}-brand(?![\w-])", re.ASCII)
ALLOWED = (ORIGIN, BRAND)

NOTHING_READ = "no file read: a check that reads nothing proves nothing"


def holds(text: str) -> bool:
    """``text`` has the name outside its allowed places."""
    for allowed in ALLOWED:
        text = allowed.sub(" ", text)
    return NAME in text.lower()


def tracked(root: Path) -> list[str]:
    """What git tracks, and what it would (a new file of a delivery not yet
    committed): ``.gitignore`` decides, as for the commit."""
    listing = ["ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    answer = subprocess.run(  # noqa: S603 -- git, with no input of anyone's
        ["git", "-C", str(root), *listing],  # noqa: S607 -- git on the PATH
        capture_output=True,
        check=True,
    )
    return [name for name in answer.stdout.decode().split("\0") if name]


def problems(root: Path, files: Iterable[str]) -> list[str]:
    """Every place of the name in ``files``; a file that is not UTF-8 is read
    with its odd bytes replaced, never passed by."""
    out: list[str] = []
    read = 0
    for name in files:
        path = root / name
        if not path.is_file():  # deleted, not yet committed
            continue
        read += 1
        if holds(name):
            out.append(f"{name}: its path")
        text = path.read_text(encoding="utf-8", errors="replace")
        out += [
            f"{name}:{number}: {line.strip()[:80]}"
            for number, line in enumerate(text.splitlines(), start=1)
            if holds(line)
        ]
    if read == 0:
        out.append(NOTHING_READ)
    return out


def selftest() -> int:
    """Every planted form is found, every allowed one passes."""
    sha = "0123abc"
    origin = f"inzoddwetrust/{TEMPLATE}@{sha}"
    planted = {
        "a word": f"USER {NAME}\n",
        "upper case": f"PRIMER_{NAME.upper()}_SKIN=1\n",
        "a part of a word": f"create{NAME.title()}App()\n",
        "the template": f"name: {TEMPLATE}\n",
        "its service": f"{TEMPLATE}-service\n",
        "an origin with no sha": f"From inzoddwetrust/{TEMPLATE}\n",
        "an origin of a branch": f"From inzoddwetrust/{TEMPLATE}@main\n",
        "an origin of another owner": f"From other/{TEMPLATE}@{sha}\n",
        "an owner ending in the owner": f"From x-{origin}\n",
        "a sha with a tail": f"From {origin}-x\n",
        "a name past the brand's": f"{TEMPLATE}-brand-x\n",
        "a name before the brand's": f"x-{TEMPLATE}-brand\n",
        "beside an allowed one": f"{origin}: the {NAME}'s form\n",
        "beside odd bytes": f"\udcff\udcfe {NAME}\n",
    }
    clean = {
        "an origin": f"# From {origin}: README.md\n",
        "the brand": f"https://github.com/o/{TEMPLATE}-brand.git\n",
        "other words": "blink, plank, bank\n",
    }
    missed: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        file = root / "file"
        for name, text in planted.items():
            file.write_text(text, encoding="utf-8", errors="surrogateescape")
            if len(problems(root, ["file"])) != 1:
                missed.append(f"planted {name!r} was not found")
        for name, text in clean.items():
            file.write_text(text, encoding="utf-8")
            if found := problems(root, ["file"]):
                missed.append(f"clean {name!r} was found: {found}")
        (root / f"{NAME}.py").write_text("x = 1\n", encoding="utf-8")
        if problems(root, [f"{NAME}.py"]) != [f"{NAME}.py: its path"]:
            missed.append("a planted path was not found")
        if problems(root, []) != [NOTHING_READ]:
            missed.append("a tree with no file passed")
    for line in missed:
        print(f"selftest: {line}", file=sys.stderr)
    print(
        f"check_names selftest: {len(planted) + 2} planted, {len(clean)} clean, "
        f"{len(missed)} missed"
    )
    return 1 if missed else 0


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="python ci/check_names.py")
    parser.add_argument("root", type=Path, nargs="?", default=ROOT)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    root: Path = args.root
    files = tracked(root)
    found = problems(root, files)
    for problem in found:
        print(problem, file=sys.stderr)
    if found:
        return 1
    print(f"{len(files)} files: the template's name is in its allowed places only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
