"""The frontend's configuration comes from the container's environment."""

import json

import pytest

from probes.docker import FILES_ENV, ROOT, docker, run_detached, wait_exit, wait_http

INSTANCE = {"LANGUAGES": "ru", "DEFAULT_LANGUAGE": "ru", **FILES_ENV}
"""An instance as the machine renders it: its languages (DM-46), and what the
domain of the tracks needs (MX-4)."""


def test_probe_DM_26_frontend_config_is_runtime_not_build_arg(
    frontend_runtime: str,
) -> None:
    dockerfile = (ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    assert [
        line
        for line in dockerfile.splitlines()
        if line.strip().upper().startswith("ARG")
    ] == []

    # One image, two instances: each serves its own host and languages. The
    # container passes a list as it is; judging it is the page's (config.ts).
    seen = {}
    for host, languages, default in (
        ("api.alpha.test", "ru", "ru"),
        ("api.beta.test", "ru,en", "en"),
    ):
        env = {
            "API_BASE_URL": host,
            "LANGUAGES": languages,
            "DEFAULT_LANGUAGE": default,
            **FILES_ENV,
        }
        container = run_detached(frontend_runtime, env)
        status, body = wait_http(container, "/config.json")
        assert status == 200
        seen[host] = json.loads(body)
    assert seen == {
        "api.alpha.test": {
            "apiBaseUrl": "https://api.alpha.test",
            "languages": "ru",
            "defaultLanguage": "ru",
        },
        "api.beta.test": {
            "apiBaseUrl": "https://api.beta.test",
            "languages": "ru,en",
            "defaultLanguage": "en",
        },
    }


@pytest.mark.parametrize(
    "missing", ["API_BASE_URL", "LANGUAGES", "DEFAULT_LANGUAGE", *FILES_ENV]
)
def test_frontend_without_a_variable_does_not_start(
    frontend_runtime: str, missing: str
) -> None:
    env = {"API_BASE_URL": "api.gamma.test", **INSTANCE}
    env.pop(missing)
    container = run_detached(frontend_runtime, env)
    assert wait_exit(container) != 0
    logs = docker("logs", container)
    assert missing.lower() in (logs.stdout + logs.stderr).lower()

    # The pair: the same image with every variable comes up and serves the page.
    up = run_detached(frontend_runtime, {"API_BASE_URL": "api.gamma.test", **INSTANCE})
    status, body = wait_http(up, "/some/route")
    assert status == 200
    assert b'<div id="app">' in body
    status, _ = wait_http(up, "/assets/missing.js")
    assert status == 404
