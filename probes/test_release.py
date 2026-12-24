"""The button of the release on this tree; no docker, no network."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from probes.docker import ROOT

TOOL = Path(".github") / "release.py"


def _tool(at: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=at,
        capture_output=True,
        text=True,
        check=False,
    )


def _copy(at: Path) -> Path:
    """What the button reads of the tree, in a repository of its own."""
    for name in (TOOL, Path("backend") / "pyproject.toml"):
        (at / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, at / name)
    for args in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", "-C", str(at), *args], check=True)
    return at


def test_probe_MX_2_the_button_chooses_the_first_version(tmp_path: Path) -> None:
    """The selftest passes; with no tag yet 0.1.0 is v0.1.0; with a version in
    the package's file the button refuses and names the file."""
    selftest = _tool(ROOT, "--selftest")
    assert selftest.returncode == 0, selftest.stderr
    assert selftest.stdout.count("selftest:") >= 40

    tags = tmp_path / "tags"
    tags.write_text("")
    chosen = _tool(ROOT, "choose", "0.1.0", str(tags))
    assert (chosen.returncode, chosen.stdout) == (0, "v0.1.0\n"), chosen.stderr

    tree = _copy(tmp_path / "tree")
    assert _tool(tree, "choose", "0.1.0", str(tags)).returncode == 0
    file = tree / "backend" / "pyproject.toml"
    text = file.read_text(encoding="utf-8")
    assert text.count('version = "0.0.0"') == 1
    file.write_text(text.replace('version = "0.0.0"', 'version = "0.1.0"'))
    refused = _tool(tree, "choose", "0.1.0", str(tags))
    assert (refused.returncode, refused.stdout) == (1, "")
    assert "backend/pyproject.toml carries the version '0.1.0'" in refused.stderr


def test_a_version_released_is_refused(tmp_path: Path) -> None:
    """Twin REPEAT: the button pressed again with the version it made."""
    tags = tmp_path / "tags"
    tags.write_text("v0.1.0\n")
    again = _tool(ROOT, "choose", "0.1.0", str(tags))
    assert again.returncode == 1
    assert again.stderr == "v0.1.0 exists: this version is released\n"
    assert _tool(ROOT, "choose", "0.1.1", str(tags)).stdout == "v0.1.1\n"


def test_a_refusal_says_what_to_do(tmp_path: Path) -> None:
    """CI still going is "wait", not "red"; a tag that is gone is said so."""
    runs = tmp_path / "runs.json"
    run = {"status": "in_progress", "conclusion": None, "run_number": 1}
    runs.write_text(json.dumps({"workflow_runs": [run]}))
    going = _tool(ROOT, "ci-green", str(runs))
    assert (going.returncode, going.stdout) == (1, "")
    assert "is still in_progress: wait" in going.stderr
    remote = tmp_path / "remote"
    remote.write_text("")
    gone = _tool(ROOT, "tag-check", "aivis-one/muxes", "v0.0.1", str(remote), "-")
    assert (gone.returncode, gone.stderr) == (1, "v0.0.1 is not on the remote\n")
    remote.write_text(f"{'a' * 40}\trefs/tags/v0.0.1\n")
    by_hand = _tool(ROOT, "tag-check", "aivis-one/muxes", "v0.0.1", str(remote), "-")
    assert by_hand.returncode == 1
    assert "tag-not-released: v0.0.1" in by_hand.stderr


def test_ci_checks_the_tool_of_the_button() -> None:
    steps = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    lines = [line.strip() for line in steps.splitlines()]
    assert "python .github/release.py --selftest" in lines
    assert "ruff check . ../probes ../ci ../.github" in lines
    assert "ruff format --check . ../probes ../ci ../.github" in lines
    assert "mypy --config-file pyproject.toml ../.github/release.py" in lines


def test_the_button_is_pressed_by_hand_and_the_alarm_hears_tags() -> None:
    """Read as text: the shell of a workflow runs on GitHub alone."""
    workflows = ROOT / ".github" / "workflows"
    button = (workflows / "release.yml").read_text(encoding="utf-8")
    assert re.search(r"(?m)^on:\n  workflow_dispatch:\n", button)
    assert 'if [ "$GITHUB_REF" != "refs/heads/main" ]; then' in button
    alarm = (workflows / "tag.yml").read_text(encoding="utf-8")
    assert re.search(r'(?m)^on:\n  push:\n    tags: \["v\*"\]\n', alarm)
