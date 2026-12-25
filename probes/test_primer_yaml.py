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


def test_the_starter_set_is_mounted_where_the_worker_looks() -> None:
    """The slot the passport may leave empty; its check is in the image of the worker,
    for the machine runs it in the service it mounts the package into."""
    slot = _entry(_primer(), "packages", "starter")
    assert isinstance(slot, dict)
    assert slot["optional"] is True
    assert slot["validate"] == "validate-starter <dir>"
    assert slot["mount"] == [{"service": "worker", "path": "/srv/starter"}]
    keep = (ROOT / "backend" / "app" / "starter" / "keep.py").read_text("utf-8")
    assert 'DIRECTORY = Path("/srv/starter")' in keep
    dockerfile = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "/usr/local/bin/validate-starter" in dockerfile


def test_the_worker_is_the_image_of_app_with_another_command() -> None:
    """What it asks of its environment is all it is given, and the machine stops it
    before the schema is changed under it."""
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    compose: object = yaml.safe_load(text)
    app = _entry(compose, "services", "app")
    worker = _entry(compose, "services", "worker")
    assert isinstance(app, dict)
    assert isinstance(worker, dict)
    assert worker["build"] == app["build"]
    assert worker["command"] == ["python", "-m", "app.worker"]
    assert worker["healthcheck"]["test"][1:] == ["python", "-m", "app.worker.pulse"]
    names = ("DATABASE_URL", "STORAGE_ENDPOINT", "STORAGE_PUBLIC_URL")
    given = {name: app["environment"][name] for name in (*names, "STORAGE_SECRET_KEY")}
    assert worker["environment"] == given
    assert worker["restart"] == "unless-stopped"
    # `ffmpeg` is killed and the tracks given back in less
    assert worker["stop_grace_period"] == "15s"
    stopped = _entry(_primer(), "stacks", "muxes", "stop_for_migrate")
    assert stopped == ["worker", "grid"]


def test_grid_is_an_image_of_its_own_and_is_given_no_more_than_the_worker() -> None:
    """The model is in no other image, and the image is not made with another model."""
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    compose: object = yaml.safe_load(text)
    worker = _entry(compose, "services", "worker")
    grid = _entry(compose, "services", "grid")
    assert isinstance(worker, dict)
    assert isinstance(grid, dict)
    assert grid["build"] == {"context": "./backend", "target": "grid"}
    assert grid["command"] == ["python", "-m", "app.grid"]
    for same in ("environment", "restart", "stop_grace_period", "depends_on"):
        assert grid[same] == worker[same]
    assert grid["healthcheck"]["test"] == worker["healthcheck"]["test"]
    stages = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8").split("FROM")
    (made,) = [each for each in stages if "COPY model/" in each]
    assert made.startswith(" base AS grid")
    assert "RUN python -m app.grid.model\n" in made
