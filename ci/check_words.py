"""No word a person reads is in the code of the product: they are all in the brand.

    python ci/check_words.py [<root>]     check, print every place
    python ci/check_words.py --selftest   planted words must be found

The product speaks Russian, so a word that got into the code is seen by its letters: a
Cyrillic one, written as it is or by its number (``\u0416``, ``&#1046;``). They are
looked for in every ``.vue``, ``.ts``, ``.js``, ``.html`` and ``.py`` of the page and of
the backend that git tracks (or would), comments too. Tests and probes may have them,
for names of parties and of people. One file of the product may as well (``ALONE``): the
sentence for when there is no brand, one line of it for a language.
"""

import argparse
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PRODUCT = ("frontend/", "backend/")
CODE = (".vue", ".ts", ".js", ".html", ".py")
TESTS = re.compile(
    r"^(backend/tests/|probes/|frontend/probes/)|/standin\.ts$|\.spec\.ts$"
)
ALONE = "frontend/src/unread.ts"
LANGUAGES = 1
LETTERS = ("backend/app/mc/titles.py", "frontend/src/screen/show/mc/voices.js")
"""What works on the letters themselves: which names may not be said aloud, and how each
letter sounds. Nobody reads a word of these."""

LETTER = re.compile(r"[\u0400-\u04ff]")
NUMBER = re.compile(
    r"\\u\{?0?04[0-9a-f]{2}|&#(?:x0?4[0-9a-f]{2}|1(?:0[2-9]\d|1\d\d|2[0-7]\d));",
    re.IGNORECASE,
)

NOTHING_READ = "no file read: a check that reads nothing proves nothing"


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
    out: list[str] = []
    read = 0
    for name in files:
        path = root / name
        if not name.startswith(PRODUCT) or not name.endswith(CODE):
            continue
        if TESTS.search(name) or name in LETTERS or not path.is_file():
            continue
        read += 1
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        found = [
            f"{name}:{number}: {line.strip()[:80]}"
            for number, line in enumerate(lines, start=1)
            if LETTER.search(line) or NUMBER.search(line)
        ]
        out += found[LANGUAGES:] if name == ALONE else found
    if read == 0:
        out.append(NOTHING_READ)
    return out


def selftest() -> int:
    """Every planted word is found, and what may have one passes."""
    word = "\u0416\u0443\u043a"
    planted = {
        "a template": ("frontend/src/A.vue", f"<p>{word}</p>\n"),
        "a script": ("frontend/src/a.ts", f"const a = '{word}'\n"),
        "a file of the donor": ("frontend/src/screen/show/a.js", f'say("{word}");\n'),
        "a page": ("frontend/index.html", f"<title>{word}</title>\n"),
        "the backend": ("backend/app/a.py", f'A = "{word}"\n'),
        "a comment": ("frontend/nginx/package.js", f"// {word}\n"),
        "a letter by its number": ("frontend/src/a.ts", "const a = '\\u0416'\n"),
        "one in the markup": ("frontend/index.html", "<p>&#1046;&#x436;</p>\n"),
        "a second sentence": (ALONE, f"a: '{word}',\nb: '{word}',\n"),
    }
    clean = {
        "a test": ("frontend/src/a.spec.ts", f"'{word}'\n"),
        "a test of the backend": ("backend/tests/a.py", f"'{word}'\n"),
        "a document": ("README.md", f"{word}\n"),
        "the one sentence": (ALONE, f"a: '{word}',\n"),
        "no Russian": ("frontend/src/a.ts", "'\u2026 \u2014 \u00d7'\n"),
    }
    missed: list[str] = []
    for name, (file, text) in {**planted, **clean}.items():
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / file).parent.mkdir(parents=True, exist_ok=True)
            (root / file).write_text(text, encoding="utf-8")
            (root / "backend").mkdir(exist_ok=True)
            (root / "backend/x.py").write_text("x = 1\n", encoding="utf-8")
            found = problems(root, [file, "backend/x.py"])
            if len(found) != (1 if name in planted else 0):
                missed.append(f"{name}: {found}")
            if problems(root, []) != [NOTHING_READ]:
                missed.append("a tree with no file passed")
    for line in missed:
        print(f"selftest: {line}", file=sys.stderr)
    print(
        f"check_words selftest: {len(planted)} planted, {len(clean)} clean, "
        f"{len(missed)} missed"
    )
    return 1 if missed else 0


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="python ci/check_words.py")
    parser.add_argument("root", type=Path, nargs="?", default=ROOT)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    root: Path = args.root
    found = problems(root, tracked(root))
    for problem in found:
        print(problem, file=sys.stderr)
    if found:
        print("its place is the brand (README, the texts)", file=sys.stderr)
        return 1
    print("no word a person reads is in the code")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
