"""The product on a server: the storage, the application, the frontend's nginx
and the machine's nginx in front, stood up in docker.

The stacks are the product's own compose files on the images the session built;
the networks and the names on them are the machine's: the frontend is
``muxes-frontend`` on the network of the edge, the storage is
``muxes-storage-muxes-storage`` on the network of its point, which only the
services that name ``STORAGE_ADDRESS`` join. comms alone is a stand-in, the one of
the backend's tests, in a container of its own under the name the machine gives
the real one: there is no bot. The config and the image of the
nginx in front are the machine's (``ci/render_edge.py``). The certificate is
made for the run and trusted by the probe alone.
"""

import http.client
import json
import os
import socket
import ssl
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from probes.brand import brand
from probes.docker import LABEL, ROOT, docker

FRONTEND = "muxes.test"
API = "api.muxes.test"
FILES = "files.muxes.test"

EDGE_NETWORK = "muxes-probe-edge"
POINT_NETWORK = "muxes-probe-point"
OUT_NETWORK = "muxes-probe-out"
EDGE = "muxes-probe-nginx"
COMMS = "muxes-probe-comms"
PRODUCT = "muxes-probe-product"
STORAGE = "muxes-probe-storage"
POINT = "muxes-storage-muxes-storage"

STACK_ENV = {
    "POSTGRES_PASSWORD": "probe-stand-in-postgres",
    "REDIS_PASSWORD": "probe-stand-in-redis",
    "EDITION": "core",
    "API_BASE_URL": API,
    "LANGUAGES": "ru",
    "DEFAULT_LANGUAGE": "ru",
    "DOMAIN_FRONTEND": FRONTEND,
    "DOMAIN_FILES": FILES,
    "STORAGE_ADDRESS": f"{POINT}:9000",
    "COMMS_API_URL": "http://comms-comms-app:8000",
    "COMMS_SERVICE_TOKEN": "probe-stand-in-of-the-token-of-comms",
    # there is no model but where comms itself is (``speak_with``)
    "LLM_ENABLED": "false",
    # nobody is there, but in probes/test_guests.py
    "COMMS_EVENTS_ADDRESS": "comms-comms-redis:6379",
    "COMMS_EVENTS_PASSWORD": "probe-stand-in-of-the-events-of-comms",
    "TELEGRAM_BOT_URL": "https://telegram.example.test/muxes_probe_bot",
    # 40 characters each, as the machine mints them: the first may be a hyphen
    "STORAGE_SECRET_KEY": "-probe-stand-in-of-the-backends-key-0001",
    "RUSTFS_SECRET_KEY": "-probe-stand-in-of-the-storages-root-001",
}

PASSPORT = f"""\
schema: 1
version: 1
server: {{ name: muxes-probe, role: test, os: ubuntu-24.04 }}
edition: core
languages: [ru]
default_language: ru
product: {{ repo: "git@github.com:aivis-one/muxes.git", ref: main }}
domains: {{ frontend: {FRONTEND}, api: {API}, files: {FILES} }}
access: {{ mode: deploy-keys }}
asked: {{}}
params: {{}}
policies:
  ssl: letsencrypt
  host: {{ swap: 4G }}
  gc: {{ keep_releases: 2, builder_cache_budget: 3G, journal_budget: 200M }}
  backup: {{ enabled: true }}
  timers: {{ gc: daily }}
packages:
  skin:
    repo: "git@github.com:aivis-one/muxes-brand.git"
    version: 0.1.0
    subpath: skin
  texts:
    repo: "git@github.com:aivis-one/muxes-brand.git"
    version: 0.1.0
    subpath: texts
cloud: {{}}
"""


# The disk of `app` and `worker`, for the one of the machine the probes run on is no
# matter of theirs: a little over the ten gigabytes under which no new music is taken.
# It is memory, and takes as much of it as is written.
DISK_MB = 10 * 1024 + 160
OVER_MB = 200
TMP = [f"/tmp:size={DISK_MB}m,mode=1777"]  # noqa: S108 -- the container's own
# `grid` leaves ten gigabytes more for the files that lie an hour.
GRID_TMP = [f"/tmp:size={2 * DISK_MB}m,mode=1777"]  # noqa: S108


@dataclass(frozen=True)
class Answer:
    """What came back: the status, every header, the body."""

    status: int
    headers: list[tuple[str, str]]
    body: bytes

    def all(self, name: str) -> list[str]:
        """Every value of the header ``name``: two of one are seen as two."""
        return [value for key, value in self.headers if key.lower() == name]


class _To(http.client.HTTPSConnection):
    """https to ``host`` at ``address``: the name and the certificate are the
    host's, as a browser has them, and no DNS is asked."""

    def __init__(self, host: str, address: tuple[str, int], trust: Path) -> None:
        self._tls = ssl.create_default_context(cafile=str(trust))
        super().__init__(host, timeout=60, context=self._tls)
        self._address = address

    def connect(self) -> None:
        plain = socket.create_connection(self._address, timeout=60)
        self.sock = self._tls.wrap_socket(plain, server_hostname=self.host)


def ask(
    address: tuple[str, int],
    trust: Path,
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> Answer:
    """One request to an ``https://`` address, by the nginx at ``address``."""
    host, _, path = url.removeprefix("https://").partition("/")
    connection = _To(host, address, trust)
    try:
        connection.request(method, f"/{path}", body=body, headers=headers or {})
        got = connection.getresponse()
        return Answer(got.status, got.getheaders(), got.read())
    finally:
        connection.close()


def certificate(at: Path) -> None:
    """``fullchain.pem`` and ``privkey.pem`` of the three domains, for a day."""
    names = ",".join(f"DNS:{name}" for name in (FRONTEND, API, FILES))
    asked = ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1"]
    files = ("-keyout", str(at / "privkey.pem"), "-out", str(at / "fullchain.pem"))
    subject = ("-subj", f"/CN={FRONTEND}", "-addext", f"subjectAltName={names}")
    subprocess.run([*asked, *subject, *files], check=True, capture_output=True)


def edge_config(at: Path) -> tuple[str, str]:
    """The image and the config of the machine's nginx, by the machine."""
    passport = at / "passport.yaml"
    passport.write_text(PASSPORT, encoding="utf-8")
    script, product = ROOT / "ci" / "render_edge.py", ROOT / "primer.yaml"
    done = subprocess.run(
        [os.environ["PRIDEM_PYTHON"], str(script), str(product), str(passport)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    said = json.loads(done.stdout)
    return str(said["image"]), str(said["config"])


class Chain:
    """The way, stood up; what a probe does with it."""

    def __init__(
        self, at: Path, backend: str, frontend: str, grid: str | None = None
    ) -> None:
        self._at = at
        self._env = at / "stack.env"
        self._images = {"app": backend, "frontend": frontend, "grid": grid or ""}
        self._address = ("", 0)
        self._starter: Path | None = None
        self._comms: str | None = None
        self._brand: Path | None = brand()

    # -- standing it up --------------------------------------------------------

    def _compose(self, project: str, *args: str, check: bool = True) -> str:
        file = {
            PRODUCT: "docker-compose.yml",
            STORAGE: "docker-compose.storage.yml",
        }[project]
        done = docker(
            *("compose", "-p", project, "--env-file", str(self._env)),
            *("-f", str(ROOT / file), "-f", str(self._at / f"{project}.json")),
            *args,
            check=check,
        )
        return done.stdout + done.stderr

    def _overrides(self) -> None:
        """What the machine adds to a compose file: images, names, networks."""

        def joined(name: str, *aliases: str) -> dict[str, object]:
            return {name: {"aliases": list(aliases)} if aliases else None}

        own: dict[str, object] = {"default": None}
        point = joined("point")
        served = "uvicorn --factory probes.storage_app:create --host 0.0.0.0"
        log = "--port 8000 --log-config logging.json --no-proxy-headers"
        app = {
            "image": self._images["app"],
            "pull_policy": "never",
            "volumes": [f"{ROOT / 'probes'}:/probe/probes:ro"],
            "environment": {"PYTHONPATH": "/app:/probe"},
            "command": f"{served} {log}".split(),
            "tmpfs": TMP,
            "networks": own | point | joined("edge", "muxes-app"),
        }
        worker: dict[str, object] = {
            "tmpfs": TMP,
            "image": self._images["app"],
            "pull_policy": "never",
            "networks": own | point,
        }
        grid: dict[str, object] = {
            **worker,
            "image": self._images["grid"],
            "tmpfs": GRID_TMP,
        }
        if not self._images["grid"]:  # the probe is of something else: it is not begun
            grid = {"image": "none", "profiles": ["grid"]}
        if self._comms is not None:
            worker["environment"] = {
                "COMMS_API_URL": self._comms,
                "LLM_ENABLED": "true",
            }
        packages = {
            "/srv/starter": self._starter,
            "/srv/texts": self._brand and self._brand / "texts",
        }
        worker["volumes"] = [  # as the machine binds a package
            {"type": "bind", "read_only": True, "source": str(at), "target": target}
            for target, at in packages.items()
            if at is not None
        ]
        frontend: dict[str, object] = {
            "image": self._images["frontend"],
            "pull_policy": "never",
            "networks": own | point | joined("edge", "muxes-frontend"),
        }
        if self._brand is not None:
            frontend["volumes"] = [
                {
                    "type": "bind",
                    "read_only": True,
                    "source": str(self._brand / slot),
                    "target": f"/srv/{slot}",
                }
                for slot in ("skin", "texts")
            ]
        networks = {
            "point": {"name": POINT_NETWORK, "external": True},
            "edge": {"name": EDGE_NETWORK, "external": True},
        }
        product = {
            "services": {
                "app": app,
                "worker": worker,
                "grid": grid,
                "frontend": frontend,
            },
            "networks": networks,
        }
        storage = {
            "services": {"muxes-storage": {"networks": own | joined("point", POINT)}},
            "networks": {"point": networks["point"]},
        }
        for project, body in ((PRODUCT, product), (STORAGE, storage)):
            (self._at / f"{project}.json").write_text(json.dumps(body))

    def up(self) -> None:
        self._env.write_text("".join(f"{k}={v}\n" for k, v in STACK_ENV.items()))
        self._overrides()
        for name in (EDGE_NETWORK, POINT_NETWORK):
            docker("network", "create", "--internal", "--label", LABEL, name)
        docker("network", "create", "--label", LABEL, OUT_NETWORK)
        double = ROOT / "backend" / "tests" / "comms_double.py"
        docker(
            *("run", "-d", "--name", COMMS, "--label", LABEL),
            *("--network", EDGE_NETWORK, "--network-alias", "comms-comms-app"),
            *("-v", f"{double}:/comms_double.py:ro", self._images["app"]),
            *("python", "/comms_double.py", "8000"),
        )
        self.start_storage()
        self.prepare()
        self._compose(PRODUCT, "up", "-d", "--wait", "postgres", "redis")
        migrate = ("python", "-m", "alembic", "upgrade", "head")
        self._compose(PRODUCT, "run", "--rm", "--no-deps", "app", *migrate)
        self._compose(PRODUCT, "up", "-d", "--no-build", "--wait")
        self._edge()

    def _edge(self) -> None:
        certs, conf = self._at / "certs", self._at / "conf"
        certs.mkdir()
        conf.mkdir()
        certificate(certs)
        image, config = edge_config(self._at)
        (conf / "pridem.conf").write_text(config, encoding="utf-8")
        docker(
            *("create", "--name", EDGE, "--label", LABEL, "--network", OUT_NETWORK),
            *("-p", "127.0.0.1::443", "-v", f"{certs}:/etc/pridem/certs:ro"),
            *("-v", f"{conf}:/etc/nginx/conf.d:ro", image),
        )
        docker("network", "connect", EDGE_NETWORK, EDGE)
        docker("start", EDGE)
        published = docker("port", EDGE, "443/tcp").stdout.split()[0]
        host, _, port = published.rpartition(":")
        self._address = (host, int(port))
        self._answers()

    def _answers(self) -> None:
        """Wait for the page and the application through the nginx in front."""
        deadline = time.monotonic() + 30
        while True:
            try:
                page = self.ask("GET", f"https://{FRONTEND}/").status
                api = self.ask("GET", f"https://{API}/no/such").status
                said = f"page {page}, api {api}"
            except OSError as error:  # nginx is not up yet
                said = str(error)
            if said == "page 200, api 404":
                return
            assert time.monotonic() < deadline, said
            time.sleep(0.5)

    def mount_brand(self, at: Path | None) -> None:
        """Another version of the brand, or none, as the machine puts it on: by a new
        container of ``frontend``."""
        self._brand = at
        self._overrides()
        self._compose(
            PRODUCT, "up", "-d", "--no-build", "--no-deps", "--wait", "frontend"
        )
        self._answers()

    def down(self) -> None:
        """Everything the chain made, whatever of it there is."""
        docker("rm", "-f", "-v", EDGE, COMMS, check=False)
        for project in (PRODUCT, STORAGE):
            if (self._at / f"{project}.json").exists():
                self._compose(project, "down", "-v", "--remove-orphans", check=False)
        for name in (EDGE_NETWORK, POINT_NETWORK, OUT_NETWORK):
            docker("network", "rm", name, check=False)

    def restart(self) -> None:
        """The application, its Redis and its database, all stopped and started."""
        self._compose(PRODUCT, "stop", "app", "redis", "postgres")
        self._compose(PRODUCT, "up", "-d", "--no-build", "--wait")
        self._answers()

    def restart_app(self) -> None:
        """The application alone, as a rollout does it."""
        self._compose(PRODUCT, "restart", "app")
        self._answers()

    @property
    def port(self) -> int:
        """Where the nginx in front listens, on the loopback."""
        return self._address[1]

    # -- the worker ------------------------------------------------------------

    def kill_worker(self) -> None:
        """At once, as the kernel does when the memory is out: it stays down."""
        self._compose(PRODUCT, "kill", "-s", "KILL", "worker")

    def start_worker(self) -> None:
        up = ("up", "-d", "--no-build", "--no-deps", "--wait")
        self._compose(PRODUCT, *up, "worker")

    def mount_starter(self, package: Path | None) -> None:
        """Another starter set, or none: the worker is made anew, as on a rollout."""
        self._starter = package
        self._overrides()
        self.start_worker()

    def speak_with(self, comms: str) -> None:
        """``worker`` with comms itself (``probes/comms.py``); people sign in through
        the stand-in as before, for a sign-in needs Telegram's own pages."""
        self._comms = comms
        self._overrides()
        self.start_worker()

    worker_pid = grid_pid = 1

    # -- grid ------------------------------------------------------------------

    def in_grid(self, code: str) -> str:
        """What ``code`` of Python prints in the container of ``grid``."""
        return self._python("grid", code)

    def kill_grid(self) -> None:
        self._compose(PRODUCT, "kill", "-s", "KILL", "grid")

    def start_grid(self) -> None:
        up = ("up", "-d", "--no-build", "--no-deps", "--wait")
        self._compose(PRODUCT, *up, "grid")

    def memory(self, service: str) -> int:
        """The bytes the container has now, as the kernel counts them."""
        code = "print(open('/sys/fs/cgroup/memory.current').read())"
        return int(self._python(service, code))

    def _python(self, service: str, code: str) -> str:
        done = self._compose(PRODUCT, "exec", "-T", service, "python", "-c", code)
        return done.strip()

    def in_worker(self, code: str) -> str:
        """What ``code`` of Python prints in the container of the worker."""
        return self._python("worker", code)

    # -- the disk of `app` -----------------------------------------------------

    def health(self) -> dict[str, object]:
        """What the machine reads of ``app``, from inside, as it does."""
        asked = "urlopen('http://127.0.0.1:8000/health').read().decode()"
        code = f"from urllib.request import urlopen; print({asked})"
        found = json.loads(self._python("app", code))
        assert isinstance(found, dict)
        return found

    def fill_disk(self) -> None:
        self._python(
            "app",
            "import os; file = os.open('/tmp/fill', os.O_CREAT | os.O_WRONLY); "
            f"os.posix_fallocate(file, 0, {OVER_MB} * 2**20)",
        )

    def free_disk(self) -> None:
        self._python("app", "import os; os.unlink('/tmp/fill')")

    def sql(self, statement: str) -> str:
        """What a hand could do in the database; the first value it gives."""
        psql = ("psql", "-U", "muxes", "-d", "muxes", "-qAt", "-v", "ON_ERROR_STOP=1")
        run = ("exec", "-T", "postgres", *psql, "-c", statement)
        return self._compose(PRODUCT, *run).strip()

    # -- the storage -----------------------------------------------------------

    def start_storage(self) -> None:
        self._compose(STORAGE, "up", "-d", "--wait", "muxes-storage")

    def stop_storage(self) -> None:
        self._compose(STORAGE, "stop", "muxes-storage")

    def wipe_storage(self) -> None:
        """What a reinstall of the server does to the music: the volume is new."""
        self._compose(STORAGE, "down", "-v")
        self.start_storage()
        self.prepare()

    def prepare(self, *args: str, key: str | None = None) -> str:
        """The job, as the machine runs it; what it said. ``key`` -- another
        secret of the backend's key, as a server that minted a new one."""
        env = () if key is None else ("-e", f"STORAGE_SECRET_KEY={key}")
        name = "muxes-storage-init"
        return self._compose(STORAGE, "run", "--rm", *env, name, *args)

    def prepare_fails(self, *args: str) -> bool:
        try:
            self.prepare(*args)
        except RuntimeError:
            return True
        return False

    def by_root(self, command: str) -> None:
        """A command of ``rc`` by the storage's root: what a hand could do."""
        secret = STACK_ENV["RUSTFS_SECRET_KEY"]
        login = f"http://muxes-storage-root:{secret}@muxes-storage:9000"
        run = ("run", "--rm", "-e", f"RC_HOST_local={login}", "-e", "HOME=/tmp")
        name = "muxes-storage-init"
        self._compose(STORAGE, *run, "--entrypoint", "/bin/sh", name, "-c", command)

    # -- requests --------------------------------------------------------------

    def ask(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
    ) -> Answer:
        return ask(self._address, self._trust, method, url, headers, body)

    def ask_with_part(
        self, method: str, url: str, headers: dict[str, str], body: bytes, sent: int
    ) -> Answer:
        """The answer to a request whose body stops after ``sent`` bytes and never
        ends. An nginx that gathers a body first has nothing to pass on: then there
        is no answer, and this is a ``TimeoutError``."""
        host, _, path = url.removeprefix("https://").partition("/")
        connection = _To(host, self._address, self._trust)
        try:
            connection.putrequest(method, f"/{path}")
            for name, value in {**headers, "Content-Length": str(len(body))}.items():
                connection.putheader(name, value)
            connection.endheaders(body[:sent])
            connection.sock.settimeout(20)
            got = connection.getresponse()
            return Answer(got.status, got.getheaders(), got.read())
        finally:
            connection.close()

    @property
    def _trust(self) -> Path:
        return self._at / "certs" / "fullchain.pem"

    def app(self, method: str, party: UUID, track: UUID, query: str = "") -> object:
        """The application's word on a track, by its domain."""
        url = f"https://{API}/probe/{party}/{track}?{query}"
        got = self.ask(method, url, {"Origin": f"https://{FRONTEND}"})
        assert got.status in (200, 503), (got.status, got.body)
        return json.loads(got.body)

    def put(self, party: UUID, track: UUID, size: int) -> None:
        assert self.app("PUT", party, track, f"size={size}") is None

    def link(self, party: UUID, track: UUID, seconds: int = 600) -> str:
        return str(self.app("POST", party, track, f"seconds={seconds}"))

    # -- the logs --------------------------------------------------------------

    def log(self, service: str) -> str:
        """All ``app``, ``worker``, ``frontend`` or ``edge`` wrote since it started."""
        if service == "edge":
            done = docker("logs", EDGE)
            return done.stdout + done.stderr
        return self._compose(PRODUCT, "logs", "--no-color", service)
