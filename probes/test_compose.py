"""The compose file refuses to run with any variable of the stack missing.

It needs docker's client and its compose plugin, no daemon: ``config`` only
reads the file.
"""

import re
from pathlib import Path

from probes.docker import ROOT, docker

STACK_ENV = {
    "POSTGRES_PASSWORD": "probe-password",
    "REDIS_PASSWORD": "probe-redis-password",
    "EDITION": "core",
    "API_BASE_URL": "api.probe.test",
    "LANGUAGES": "en,ru",
    "DEFAULT_LANGUAGE": "en",
}


def _config(env_file: Path) -> tuple[int, str]:
    result = docker(
        "compose",
        "-f",
        str(ROOT / "docker-compose.yml"),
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


def test_probe_MX_1_compose_needs_every_variable_of_the_stack(tmp_path: Path) -> None:
    """Without any one variable, or with it empty, compose stops and names it.

    Changed by MX-1: the stack's variables are held equal to ``env`` of
    primer.yaml, so a key added there and forgotten here is red.
    """
    assert set(STACK_ENV) == _keys_of_env()
    full = tmp_path / "full.env"
    full.write_text("".join(f"{k}={v}\n" for k, v in STACK_ENV.items()))
    assert _config(full) == (0, "")
    for missing in STACK_ENV:
        partial = tmp_path / f"without-{missing}.env"
        partial.write_text(
            "".join(f"{k}={v}\n" for k, v in STACK_ENV.items() if k != missing)
        )
        code, err = _config(partial)
        assert code != 0
        assert missing in err
        empty = tmp_path / f"empty-{missing}.env"
        empty.write_text(partial.read_text() + f"{missing}=\n")
        code, err = _config(empty)
        assert code != 0
        assert missing in err
