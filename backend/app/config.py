# From inzoddwetrust/primer-panel@a8e18fe: backend/app/config.py (the two addresses)
"""Settings of the running backend, read from the environment at start.

Every field is required and non-empty; a missing, empty or unknown one, or an
address that is not one, stops the start with its name. ``PRIMER_RELEASE`` and
``PRIMER_COMMIT`` are build arguments the image turns into its environment
(contract 3 rule 19).

``DATABASE_URL``, ``REDIS_URL``, ``COMMS_EVENTS_URL``, ``STORAGE_SECRET_KEY`` and
``COMMS_SERVICE_TOKEN`` are secrets: they are
``SecretStr``, shown as stars in every repr, and no error shows a value it was
given (``hide_input_in_errors``): an error of one variable would otherwise print the
tail of the others, a piece of a password in the log.

Three sets: ``Common`` -- the database and the storage, all that ``grid`` has;
``WorkerSettings`` -- and comms, its API and its stream; and ``Settings``, of ``app``.
No module-level instance: ``create_app`` builds one and hands it to the request through
``app.core.state``, ``app/worker`` its own.
"""

import re

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from redis.asyncio.connection import parse_url
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.editions import EDITIONS

DATABASE_DRIVER = "postgresql+asyncpg"


def checked_database_url(value: str) -> str:
    """``value`` if it is the address of a Postgres database; the refusal names
    the variable and never the value."""
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        url = None
    if url is None or url.drivername != DATABASE_DRIVER or not url.host:
        raise ValueError(f"DATABASE_URL is not {DATABASE_DRIVER}://<host>/<database>")
    if not url.database:
        raise ValueError("DATABASE_URL names no database")
    return value


def checked_redis_url(value: str, name: str = "REDIS_URL") -> str:
    """``value`` if it is the address of a Redis database, its number given:
    the client would take a path that is no number for database 0."""
    try:
        options = parse_url(value)
    except ValueError:
        options = {}
    if "host" not in options or "db" not in options:
        raise ValueError(f"{name} is not redis://<host>/<number>")
    return value


def checked_origin(name: str, scheme: str, value: str) -> str:
    """``value`` if it is ``<scheme>://<host>`` and nothing more: no path, no
    credentials. The refusal names the variable ``name``, never the value."""
    if not re.fullmatch(rf"{scheme}://[A-Za-z0-9.-]+(:[0-9]+)?", value):
        raise ValueError(f"{name} is not {scheme}://<host>")
    return value


class Common(BaseSettings):
    """What the container of ``grid`` is given, and those of the others too."""

    model_config = SettingsConfigDict(
        populate_by_name=True, extra="ignore", hide_input_in_errors=True
    )

    release: str = Field(validation_alias="PRIMER_RELEASE", min_length=1)
    commit: str = Field(validation_alias="PRIMER_COMMIT", min_length=1)
    database_url: SecretStr = Field(validation_alias="DATABASE_URL", min_length=1)
    # The storage of the tracks: where the backend reaches it, on the network
    # of the box, and where a browser does, the domain `files`.
    storage_endpoint: str = Field(validation_alias="STORAGE_ENDPOINT")
    storage_public_url: str = Field(validation_alias="STORAGE_PUBLIC_URL")
    storage_secret_key: SecretStr = Field(
        validation_alias="STORAGE_SECRET_KEY", min_length=1
    )

    @field_validator("database_url")
    @classmethod
    def _database_address(cls, value: SecretStr) -> SecretStr:
        checked_database_url(value.get_secret_value())
        return value

    @field_validator("storage_endpoint")
    @classmethod
    def _storage_address(cls, value: str) -> str:
        return checked_origin("STORAGE_ENDPOINT", "http", value)

    @field_validator("storage_public_url")
    @classmethod
    def _files_address(cls, value: str) -> str:
        return checked_origin("STORAGE_PUBLIC_URL", "https", value)


class WithComms(Common):
    """comms: its address on the network of the server, the token it takes, and whether
    it may be asked for the answer of a language model."""

    comms_api_url: str = Field(validation_alias="COMMS_API_URL")
    comms_service_token: SecretStr = Field(
        validation_alias="COMMS_SERVICE_TOKEN", min_length=1
    )
    llm_enabled: bool = Field(validation_alias="LLM_ENABLED")

    @field_validator("comms_api_url")
    @classmethod
    def _comms_address(cls, value: str) -> str:
        return checked_origin("COMMS_API_URL", "http", value)


class WorkerSettings(WithComms):
    """The environment of the worker container."""

    # The Redis of comms, where the bot's answers are put.
    comms_events_url: SecretStr = Field(
        validation_alias="COMMS_EVENTS_URL", min_length=1
    )

    @field_validator("comms_events_url")
    @classmethod
    def _events_address(cls, value: SecretStr) -> SecretStr:
        checked_redis_url(value.get_secret_value(), "COMMS_EVENTS_URL")
        return value


class Settings(WithComms):
    """The environment of the app container."""

    edition: str = Field(validation_alias="EDITION", min_length=1)
    redis_url: SecretStr = Field(validation_alias="REDIS_URL", min_length=1)
    # The page and the API, as a browser has them.
    frontend_origin: str = Field(validation_alias="FRONTEND_ORIGIN")
    api_origin: str = Field(validation_alias="API_ORIGIN")
    # The bot in Telegram: the code on the screen of a party leads there.
    telegram_bot_url: str = Field(validation_alias="TELEGRAM_BOT_URL")

    @field_validator("edition")
    @classmethod
    def _known_edition(cls, value: str) -> str:
        if value not in EDITIONS:
            raise ValueError(
                f"EDITION {value!r} is not one of {sorted(EDITIONS)} of this backend"
            )
        return value

    @field_validator("frontend_origin")
    @classmethod
    def _page_address(cls, value: str) -> str:
        return checked_origin("FRONTEND_ORIGIN", "https", value)

    @field_validator("api_origin")
    @classmethod
    def _api_address(cls, value: str) -> str:
        return checked_origin("API_ORIGIN", "https", value)

    @field_validator("telegram_bot_url")
    @classmethod
    def _bot_address(cls, value: str) -> str:
        if not re.fullmatch(r"https://[A-Za-z0-9.-]+/[A-Za-z0-9_]{5,32}", value):
            raise ValueError("TELEGRAM_BOT_URL is not https://<host>/<bot>")
        return value

    @field_validator("redis_url")
    @classmethod
    def _redis_address(cls, value: SecretStr) -> SecretStr:
        checked_redis_url(value.get_secret_value())
        return value
