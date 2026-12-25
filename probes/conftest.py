"""Images built once per probe session, removed at its end."""

import os
from collections.abc import Iterator

import pytest

from probes.chain import Chain
from probes.comms import Bot
from probes.docker import build, docker, remove_labelled

RELEASE = "v0.0.0-probe"
COMMIT = "fedcba9876543210fedcba9876543210fedcba98"
BUILD_ARGS = {"PRIMER_RELEASE": RELEASE, "PRIMER_COMMIT": COMMIT}

BACKEND_RUNTIME = "muxes-probe/backend:runtime"
BACKEND_GRID = "muxes-probe/backend:grid"
BACKEND_TEST = "muxes-probe/backend:test"
FRONTEND_RUNTIME = "muxes-probe/frontend:runtime"
COMMS_RUNTIME = "muxes-probe/comms:runtime"


@pytest.fixture(scope="session")
def daemon() -> Iterator[None]:
    """A docker daemon, or the session errors: these probes have no other color."""
    docker("version")
    yield
    remove_labelled()


def _built(context: str, tag: str, target: str, args: dict[str, str]) -> str:
    result = build(context, tag, target, args)
    assert result.returncode == 0, result.stderr
    return tag


@pytest.fixture(scope="session")
def backend_runtime(daemon: None) -> str:
    return _built("backend", BACKEND_RUNTIME, "runtime", BUILD_ARGS)


@pytest.fixture(scope="session")
def backend_test(daemon: None) -> str:
    return _built("backend", BACKEND_TEST, "test", BUILD_ARGS)


@pytest.fixture(scope="session")
def backend_grid(daemon: None) -> str:
    return _built("backend", BACKEND_GRID, "grid", BUILD_ARGS)


@pytest.fixture(scope="session")
def frontend_runtime(daemon: None) -> str:
    return _built("frontend", FRONTEND_RUNTIME, "runtime", BUILD_ARGS)


@pytest.fixture(scope="session")
def comms_image(daemon: None) -> str:
    """comms itself, of the commit ``primer.lock`` names: CI clones it."""
    release = {"PRIMER_RELEASE": "v0.0.0", "PRIMER_COMMIT": COMMIT}
    return _built(os.environ["MUXES_COMMS"], COMMS_RUNTIME, "runtime", release)


@pytest.fixture(scope="session")
def bot(
    chain: Chain, comms_image: str, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Bot]:
    """The bot of the product: comms, and a stand-in of Telegram behind it."""
    made = Bot(tmp_path_factory.mktemp("comms"), comms_image)
    try:
        made.up()
        chain.speak_with(made.URL)
        yield made
    finally:
        made.down()


@pytest.fixture(scope="session")
def chain(
    backend_runtime: str,
    frontend_runtime: str,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Chain]:
    """The way of a track through both proxies of a server (probes/chain.py)."""
    made = Chain(tmp_path_factory.mktemp("chain"), backend_runtime, frontend_runtime)
    try:
        made.up()
        yield made
    finally:
        made.down()
