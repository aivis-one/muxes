"""What of ``primer.yaml`` the machine takes and only a rollout would tell."""

import yaml

from probes.docker import ROOT


def _entry(of: object, *path: str) -> object:
    for name in path:
        assert isinstance(of, dict), path
        of = of[name]
    return of


def _primer() -> object:
    text = (ROOT / "primer.yaml").read_text(encoding="utf-8")
    parsed: object = yaml.safe_load(text)
    return parsed


def test_the_first_route_to_the_frontend_is_the_page() -> None:
    """After a rollout the machine asks ``/`` of the first route that goes to
    the frontend and wants 200: were it ``files``, whose root is 404, the
    rollout would stop. ``pridem check`` does not see it."""
    routes = _entry(_primer(), "host", "routes")
    assert isinstance(routes, dict)
    front = [name for name, route in routes.items() if route["to"] == "frontend:80"]
    assert front == ["frontend", "files"]


def test_the_sign_in_is_always_on_and_comms_is_beside() -> None:
    """Without the option comms has no sign-in, and nobody would come in; the
    passport of a server may switch off what is not required."""
    primer = _primer()
    assert _entry(primer, "options") == ["telegram", "login"]
    assert _entry(primer, "options_required") == ["telegram", "login"]
    assert _entry(primer, "editions", "core") == {"services": ["comms"]}
    comms = _entry(primer, "dependencies", "comms")
    assert isinstance(comms, dict)
    assert comms["data"] == {"profile": "comms-profile"}


def test_the_music_is_in_no_backup_and_never_laid_on_disk() -> None:
    """The machine archives the volumes of ``persistent: true`` alone; and its
    nginx passes a track on only where it is told to."""
    storage = _entry(_primer(), "stacks", "muxes-storage")
    assert isinstance(storage, dict)
    assert storage["expose"]["files"]["port"] == 9000
    assert "persistent" not in storage
    files = _entry(_primer(), "host", "routes", "files")
    assert files == {
        "to": "frontend:80",
        "only": True,
        "paths": {"/": {}, "/music/": {"buffering": False}},
    }
    template = ROOT / "frontend" / "nginx" / "default.conf.template"
    assert "proxy_max_temp_file_size 0;" in template.read_text(encoding="utf-8")
