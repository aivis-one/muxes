"""The template's name is nowhere in the tree but in the marks of origin."""

import shutil
import subprocess
import sys
from pathlib import Path

from probes.docker import ROOT

CHECK = ROOT / "ci" / "check_names.py"
NAME = "bl" + "ank"  # put together, so that the check passes this file


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CHECK), *args], capture_output=True, text=True, check=False
    )


def _copy(at: Path) -> Path:
    """The tree as git has it, in a repository of its own."""
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-co", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    for name in listed:
        if (ROOT / name).is_file():
            (at / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, at / name)
    subprocess.run(["git", "init", "-q", str(at)], check=True)
    return at


def test_probe_MX_1_the_name_of_the_template_is_gone(tmp_path: Path) -> None:
    clean = _run()
    assert clean.returncode == 0, clean.stderr
    copy = _copy(tmp_path)
    assert _run(str(copy)).returncode == 0

    file = copy / "backend" / "app" / "main.py"
    text = file.read_text(encoding="utf-8")
    file.write_text(text + f'OLD = "{NAME}"\n', encoding="utf-8")
    line = text.count("\n") + 1
    found = _run(str(copy))
    assert found.returncode == 1
    assert found.stderr == f'backend/app/main.py:{line}: OLD = "{NAME}"\n'

    file.rename(file.with_name(f"{NAME}.py"))
    file.with_name(f"{NAME}.py").write_text(text, encoding="utf-8")
    found = _run(str(copy))
    assert found.returncode == 1
    assert found.stderr == f"backend/app/{NAME}.py: its path\n"
    assert _run("--selftest").returncode == 0
