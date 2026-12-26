"""comms itself, of the release ``primer.lock`` names, beside the product, and a
stand-in of Telegram and of a language model behind it (``probes/telegram.py``).

The stack is comms' own compose file, from the clone at ``MUXES_COMMS``; what the
machine adds to it is added here: the image, the profile and the texts of the brand at
their paths, the networks. comms has no setting for the address of Telegram, and none is
asked of it: the stand-in is ``api.telegram.org`` on the network of the probe, with a
certificate made for the run, which comms trusts by a file of authorities that has one
more.
"""

import http.client
import json
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from probes.brand import brand
from probes.chain import OUT_NETWORK, POINT_NETWORK, STACK_ENV
from probes.docker import LABEL, ROOT, docker

PROJECT = "muxes-probe-comms-itself"
TELEGRAM = "muxes-probe-telegram"
NAME = "api.telegram.org"
MODEL = "model.example.test"
OFF = "off"
SERVICES = ("comms-app", "comms-worker", "comms-consumer")

ENV = {
    "POSTGRES_PASSWORD": "probe-stand-in-postgres-of-comms",
    "COMMS_SERVICE_TOKEN": STACK_ENV["COMMS_SERVICE_TOKEN"],
    "COMMS_EVENTS_PASSWORD": STACK_ENV["COMMS_EVENTS_PASSWORD"],
    "TELEGRAM_ENABLED": "true",
    "LOGIN_ENABLED": "true",
    "TELEGRAM_INBOUND_ENABLED": "true",
    "EMAIL_ENABLED": "false",
    "LLM_ENABLED": "true",
    "LLM_KEY_SETS": json.dumps(
        {
            "llm.text": {
                "endpoint": f"https://{MODEL}/v1",
                "key": "invented-key-of-the-probe",
                "model": "invented/model-1",
                "gateway": True,
            }
        },
        separators=(",", ":"),
    ),
    "LOGIN_EMAIL_ENABLED": "false",
    "EMAIL_OPEN_ENABLED": "false",
    "OAUTH_ENABLED": "false",
    "TELEGRAM_BOT_TOKEN": "7000000000:AAInventedInventedInventedInvented00",
    "TELEGRAM_BOT_URL": STACK_ENV["TELEGRAM_BOT_URL"],
    "TELEGRAM_BOT_ID": "7000000000",
    "TELEGRAM_LOGIN_CLIENT_SECRET": "probe-stand-in-of-the-login-0001",
    "INBOUND_STORAGE_ADDRESS": STACK_ENV["STORAGE_ADDRESS"],
    "PRODUCT_STORAGE_ADDRESS": STACK_ENV["STORAGE_ADDRESS"],
    "LANGUAGES": "ru",
    "DEFAULT_LANGUAGE": "ru",
    # with their options off the machine writes a word of its own, and nobody reads it
    **dict.fromkeys(
        (
            "EMAIL_MAILGUN_API_KEY",
            "EMAIL_MAILGUN_DOMAIN",
            "EMAIL_FROM_ADDRESS",
            "EMAIL_MAILGUN_REGION",
            "LOGIN_CODE_PEPPER",
            "EMAIL_OPEN_URL",
            "OAUTH_CLIENT_HOSTS",
            "OAUTH_ISSUER",
            "OAUTH_RESOURCE_URL",
            "COMMS_AUTH_DB_PASSWORD",
        ),
        OFF,
    ),
}


@dataclass
class Shown:
    """A message in a chat. ``was`` -- what it said before, in order."""

    id: int
    text: str
    was: list[str]
    file: str | None
    buttons: dict[str, str]


class Bot:
    """What a person has of the product in Telegram, and what comms has of it."""

    URL = "http://comms-itself:8000"

    def __init__(self, at: Path, image: str) -> None:
        self._at, self._image = at, image
        self._port = 0

    def _compose(self, *args: str, check: bool = True) -> str:
        deploy = Path(os.environ["MUXES_COMMS"]) / "deploy" / "docker-compose.yml"
        done = docker(
            *("compose", "-p", PROJECT, "--env-file", str(self._at / "env")),
            *("-f", str(deploy), "-f", str(self._at / "more.json"), *args),
            check=check,
        )
        return done.stdout + done.stderr

    def _authorities(self) -> None:
        """The certificate of the stand-in, and the authorities of the image with it."""
        names = f"subjectAltName=DNS:{NAME},DNS:{MODEL}"
        subject = ("-subj", f"/CN={NAME}", "-addext", names)
        subprocess.run(
            [
                *("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes"),
                *("-days", "1", *subject, "-keyout", str(self._at / "key.pem")),
                *("-out", str(self._at / "own.pem")),
            ],
            check=True,
            capture_output=True,
        )
        code = "import certifi; print(certifi.where()); print(certifi.contents())"
        said = docker("run", "--rm", self._image, "python", "-c", code).stdout
        self._trusted, _, known = said.partition("\n")
        own = (self._at / "own.pem").read_text()
        (self._at / "trusted.pem").write_text(f"{known}\n{own}")
        for each in self._at.iterdir():
            each.chmod(0o644)

    def _write(self) -> None:
        (self._at / "env").write_text("".join(f"{k}={v}\n" for k, v in ENV.items()))
        trusted = f"{self._at / 'trusted.pem'}"
        service = {
            "image": self._image,
            "pull_policy": "never",
            "environment": {
                "TEMPLATES_DIR": "/srv/profile",
                "TEMPLATES_TEXTS_DIR": "/srv/texts",
                "SSL_CERT_FILE": self._trusted,
            },
            "volumes": [
                f"{ROOT / 'comms-profile'}:/srv/profile:ro",
                f"{brand() / 'texts' / 'comms'}:/srv/texts:ro",
                f"{trusted}:{self._trusted}:ro",
            ],
        }
        names = {"comms-app": ["comms-itself"], "comms-redis": ["comms-comms-redis"]}
        services = {
            name: {
                **(service if name in SERVICES else {}),
                "networks": {
                    "comms-internal": None,
                    "point": {"aliases": names.get(name, [])},
                },
            }
            for name in (*SERVICES, "comms-redis")
        }
        point = {"name": POINT_NETWORK, "external": True}
        whole = {"services": services, "networks": {"point": point}}
        (self._at / "more.json").write_text(json.dumps(whole))

    def up(self) -> None:
        self._authorities()
        self._write()
        double = ROOT / "probes" / "telegram.py"
        docker(
            *("create", "--name", TELEGRAM, "--label", LABEL, "--network", OUT_NETWORK),
            *("-p", "127.0.0.1::8080", "-v", f"{self._at}:/run/certs:ro"),
            *("-v", f"{double}:/telegram.py:ro", "--user", "0", self._image),
            *("python", "/telegram.py", "/run/certs/own.pem", "/run/certs/key.pem"),
        )
        named = ("--alias", NAME, "--alias", MODEL)
        docker("network", "connect", *named, POINT_NETWORK, TELEGRAM)
        docker("start", TELEGRAM)
        published = docker("port", TELEGRAM, "8080/tcp").stdout.split()[0]
        self._port = int(published.rpartition(":")[2])
        self._compose("up", "-d", "--wait", "comms-postgres", "comms-redis")
        self._compose(
            "run", "--rm", "--no-deps", "comms-app", "alembic", "upgrade", "head"
        )
        self.start()

    def start(self) -> None:
        self._compose("up", "-d", "--no-build", "--wait", *SERVICES)

    def stop(self) -> None:
        """comms is down: what people send stays with Telegram."""
        self._compose("stop", *SERVICES)

    def down(self) -> None:
        docker("rm", "-f", "-v", TELEGRAM, check=False)
        if (self._at / "more.json").exists():
            self._compose("down", "-v", "--remove-orphans", check=False)

    def log(self) -> str:
        return self._compose("logs", "--no-color")

    # -- the people --------------------------------------------------------------------

    def _ask(self, method: str, path: str, body: bytes | None = None) -> bytes:
        side = http.client.HTTPConnection("127.0.0.1", self._port, timeout=30)
        side.request(method, path, body)
        answer = side.getresponse()
        given = answer.read()
        side.close()
        assert answer.status == 200, answer.status
        return given

    def says(self, who: int, **message: object) -> None:
        """A message of a person to the bot, as Telegram has it."""
        self._ask("POST", "/came", json.dumps({"who": who, **message}).encode())

    def sends(self, who: int, name: str, body: bytes, **about: object) -> None:
        """A track, its file with Telegram."""
        self._ask("PUT", f"/file/{name}", body)
        audio = {
            "file_id": name,
            "file_unique_id": f"of-{name}",
            "duration": 6,
            "file_size": len(body),
            **about,
        }
        self.says(who, audio=audio)

    def chat(self, who: int) -> list[Shown]:
        """All the bot wrote to the person, in order, as it is now."""
        sent = json.loads(self._ask("GET", "/sent"))
        return [
            Shown(**{name: each[name] for name in Shown.__annotations__})
            for each in sent
            if each["chat_id"] == str(who)
        ]

    def heard(self, who: int) -> list[str]:
        return [each.text for each in self.chat(who)]

    def press(self, who: int, shown: Shown, label: str) -> None:
        """Not at the very moment it comes: comms drops a press of a message it has not
        written down yet, and a person reads first."""
        time.sleep(1)
        asked = {"who": who, "message": shown.id, "data": shown.buttons[label]}
        self._ask("POST", "/press", json.dumps(asked).encode())

    def refuse(self, **what: list[str]) -> None:
        """From now on, and nothing else (``probes/telegram.py``)."""
        self._ask("POST", "/refuse", json.dumps(what).encode())

    def written(self) -> list[tuple[str, str]]:
        """What the model was told of the show, and what it said, each time."""
        asked = json.loads(self._ask("GET", "/asked"))
        return [
            (str(each["letter"]["messages"][-1]["content"]), str(each["said"]))
            for each in asked
        ]

    def requests(self) -> list[dict[str, object]]:
        """The whole of each request to the model, as comms made it."""
        return [each["letter"] for each in json.loads(self._ask("GET", "/asked"))]

    def sql(self, statement: str) -> str:
        psql = ("psql", "-U", "comms", "-d", "comms", "-qAt", "-v", "ON_ERROR_STOP=1")
        return self._compose("exec", "-T", "comms-postgres", *psql, "-c", statement)
