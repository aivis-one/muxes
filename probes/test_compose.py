"""The compose file refuses to run with any variable of the stack missing.

It needs docker's client and its compose plugin, no daemon: ``config`` only
reads the file.
"""

import re
from pathlib import Path

import pytest

from probes.chain import STACK_ENV as WHOLE
from probes.docker import ROOT, docker

# The compose files, one of each stack, and the variables each asks.
STORAGE = {"STORAGE_SECRET_KEY", "RUSTFS_SECRET_KEY"}
STACKS = {
    "docker-compose.yml": set(WHOLE) - {"RUSTFS_SECRET_KEY"},
    "docker-compose.storage.yml": STORAGE,
}


def _config(file: str, env_file: Path) -> tuple[int, str]:
    result = docker(
        "compose",
        "-f",
        str(ROOT / file),
        "-p",
        "muxes-probe",
        "--env-file",
        str(env_file),
        "config",
        "-q",
        check=False,
    )
    return result.returncode, result.stderr


def _keys_of_env() -> set[str]:
    """The keys under ``env:`` of primer.yaml, read by their form in the file."""
    text = (ROOT / "primer.yaml").read_text(encoding="utf-8")
    block = re.search(r"(?m)^env:.*\n((?:[ #].*\n|\n)+)", text)
    assert block is not None
    return set(re.findall(r"(?m)^  ([A-Z_]+):", block.group(1)))


@pytest.mark.parametrize("file", sorted(STACKS))
def test_probe_MX_1_compose_needs_every_variable_of_the_stack(
    file: str, tmp_path: Path
) -> None:
    """Without any one variable, or with it empty, compose stops and names it.

    Changed by MX-1: the stack's variables are held equal to ``env`` of
    primer.yaml, so a key added there and forgotten here is red.

    Changed by MX-4: two stacks, each with its own variables; together they are
    ``env`` of primer.yaml.
    """
    assert set().union(*STACKS.values()) == set(WHOLE) == _keys_of_env()
    env = {name: WHOLE[name] for name in STACKS[file]}
    full = tmp_path / "full.env"
    full.write_text("".join(f"{k}={v}\n" for k, v in env.items()))
    assert _config(file, full) == (0, "")
    for missing in env:
        partial = tmp_path / f"without-{missing}.env"
        partial.write_text(
            "".join(f"{k}={v}\n" for k, v in env.items() if k != missing)
        )
        code, err = _config(file, partial)
        assert code != 0
        assert missing in err
        empty = tmp_path / f"empty-{missing}.env"
        empty.write_text(partial.read_text() + f"{missing}=\n")
        code, err = _config(file, empty)
        assert code != 0
        assert missing in err
