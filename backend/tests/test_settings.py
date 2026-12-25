"""The backend refuses to start on a missing or unknown environment.

Changed by MX-1: ``DATABASE_URL`` and ``REDIS_URL`` are settings too, and no
refusal shows a value.
"""

import traceback

import pytest
from pydantic import ValidationError
from pydantic_settings import SettingsConfigDict

from app.config import Common, Settings, WorkerSettings
from tests.conftest import COMMIT, RELEASE

DATABASE = "postgresql+asyncpg://muxes:invented-password-0001@db:5432/muxes"
REDIS = "redis://:invented-password-0002@redis:6379/0"
GOOD = {
    "EDITION": "core",
    "PRIMER_RELEASE": RELEASE,
    "PRIMER_COMMIT": COMMIT,
    "DATABASE_URL": DATABASE,
    "REDIS_URL": REDIS,
    "STORAGE_ENDPOINT": "http://muxes-storage-muxes-storage:9000",
    "STORAGE_PUBLIC_URL": "https://files.example.test",
    "STORAGE_SECRET_KEY": "invented-secret-0003",
    "FRONTEND_ORIGIN": "https://party.example.test",
    "API_ORIGIN": "https://api.example.test",
    "COMMS_API_URL": "http://comms-comms-app:8000",
    "COMMS_SERVICE_TOKEN": "invented-secret-0004",
    "LLM_ENABLED": "true",
    "TELEGRAM_BOT_URL": "https://telegram.example.test/muxes_bot",
}


def test_the_environment_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in GOOD.items():
        monkeypatch.setenv(name, value)
    settings = Settings()
    assert (settings.edition, settings.release, settings.commit) == (
        "core",
        RELEASE,
        COMMIT,
    )
    assert settings.database_url.get_secret_value() == DATABASE
    assert settings.redis_url.get_secret_value() == REDIS
    assert settings.storage_endpoint == GOOD["STORAGE_ENDPOINT"]
    assert settings.storage_public_url == GOOD["STORAGE_PUBLIC_URL"]
    assert settings.storage_secret_key.get_secret_value() == "invented-secret-0003"
    assert settings.frontend_origin == GOOD["FRONTEND_ORIGIN"]
    assert settings.api_origin == GOOD["API_ORIGIN"]
    assert settings.comms_api_url == GOOD["COMMS_API_URL"]
    assert settings.telegram_bot_url == GOOD["TELEGRAM_BOT_URL"]
    assert settings.comms_service_token.get_secret_value() == "invented-secret-0004"
    assert "invented" not in repr(settings)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("EDITION", "school"),
        ("EDITION", ""),
        ("PRIMER_RELEASE", ""),
        ("PRIMER_COMMIT", ""),
        ("DATABASE_URL", ""),
        ("REDIS_URL", ""),
        ("STORAGE_ENDPOINT", ""),
        ("STORAGE_PUBLIC_URL", ""),
        ("STORAGE_SECRET_KEY", ""),
        ("FRONTEND_ORIGIN", ""),
        ("API_ORIGIN", ""),
        ("COMMS_API_URL", ""),
        ("COMMS_SERVICE_TOKEN", ""),
        ("LLM_ENABLED", ""),
        ("TELEGRAM_BOT_URL", ""),
        ("TELEGRAM_BOT_URL", "https://telegram.example.test/"),
        ("TELEGRAM_BOT_URL", "https://telegram.example.test/muxes_bot?start=x"),
    ],
)
def test_an_unknown_or_empty_value_names_its_variable(name: str, value: str) -> None:
    with pytest.raises(ValidationError, match=name):
        Settings.model_validate({**GOOD, name: value})


@pytest.mark.parametrize("name", sorted(GOOD))
def test_a_missing_variable_is_named(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for other, value in GOOD.items():
        if other == name:
            monkeypatch.delenv(other, raising=False)
        else:
            monkeypatch.setenv(other, value)
    with pytest.raises(ValidationError, match=name):
        Settings()


EVENTS = {"COMMS_EVENTS_URL": "redis://:invented-secret-0005@comms-events:6379/0"}


@pytest.mark.parametrize("name", ["COMMS_API_URL", "COMMS_SERVICE_TOKEN", *EVENTS])
def test_the_worker_needs_comms_with_its_stream(name: str) -> None:
    """Added by MX-15: it speaks with the guests."""
    given = {**GOOD, **EVENTS}
    kept = WorkerSettings.model_validate(given)
    assert kept.comms_events_url.get_secret_value() == EVENTS["COMMS_EVENTS_URL"]
    assert "invented" not in repr(kept)
    with pytest.raises(ValidationError, match=name):
        WorkerSettings.model_validate({**given, name: ""})
    del given[name]
    with pytest.raises(ValidationError, match=name):
        WorkerSettings.model_validate(given)


def test_grid_needs_less(monkeypatch: pytest.MonkeyPatch) -> None:
    """The database and the storage, and nothing else: each is asked for by name.
    Changed by MX-15: of ``worker`` it is true no more."""
    ours = {"PRIMER_RELEASE", "PRIMER_COMMIT", "DATABASE_URL"} | {
        name for name in GOOD if name.startswith("STORAGE_")
    }
    for name in GOOD:
        monkeypatch.delenv(name, raising=False)
    for name in ours:
        monkeypatch.setenv(name, GOOD[name])
    assert Common().database_url.get_secret_value() == DATABASE
    for name in ours:
        with monkeypatch.context() as patch:
            patch.delenv(name)
            with pytest.raises(ValidationError, match=name):
                Common()


class _Shown(Settings):
    """The settings as they would be without ``hide_input_in_errors``."""

    model_config = SettingsConfigDict(hide_input_in_errors=False)


@pytest.mark.parametrize("missing", sorted(GOOD))
def test_a_refusal_shows_no_piece_of_a_secret(
    missing: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The error of a missing variable quotes the end of the whole set, some 25
    characters, and ``SecretStr`` does not cover it: the settings are not built
    yet. Each address ends with an invented secret, so whichever variable is
    missing, one stands last. The pair: with the input shown, the same set does
    give a piece of it away -- the secret stands where it would be seen."""
    secrets = {
        "DATABASE_URL": "postgresql+asyncpg://m:p@db/invented-secret-of-db",
        "REDIS_URL": "redis://:invented-secret-of-redis@r/0",
        "STORAGE_PUBLIC_URL": "https://secret-of.test",
        "STORAGE_SECRET_KEY": "invented-secret-of-storage",
        "COMMS_API_URL": "http://secret-of:8000",
        "COMMS_SERVICE_TOKEN": "invented-secret-of-comms",
        "LLM_ENABLED": "false",
        "API_ORIGIN": "https://secret-of.test",
        "TELEGRAM_BOT_URL": "https://secret-of.t/muxes",
    }
    for name, value in {**GOOD, **secrets}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv(missing)
    with pytest.raises(ValidationError, match=missing) as shown:
        _Shown()
    assert "input_value" in str(shown.value)
    assert "secret-of" in str(shown.value)

    with pytest.raises(ValidationError, match=missing) as refused:
        Settings()
    said = "".join(traceback.format_exception(refused.value))
    assert "input_value" not in said
    assert "secret-of" not in said


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DATABASE_URL", "SEKRET"),
        ("DATABASE_URL", "postgresql+asyncpg://u:p@h:SEKRET/d"),
        ("DATABASE_URL", "postgres://u:SEKRET@h:5432/d"),
        ("DATABASE_URL", "postgresql+asyncpg://u:SEKRET@/d"),
        ("DATABASE_URL", "postgresql+asyncpg://u:SEKRET@h:5432"),
        ("DATABASE_URL", "postgresql+asyncpg://u:SEKRET@h:5432/"),
        ("REDIS_URL", "SEKRET"),
        ("REDIS_URL", "http://:SEKRET@redis:6379/0"),
        ("REDIS_URL", "redis://:p@redis:SEKRET/0"),
        ("REDIS_URL", "redis://:SEK/RET@redis:6379/0"),
        ("REDIS_URL", "redis://:SEKRET@/0"),
        ("REDIS_URL", "redis://:SEKRET@redis:6379"),
        ("REDIS_URL", "redis://:SEKRET@redis:6379/x"),
        ("REDIS_URL", "redis://[SEKRET/0"),
        ("STORAGE_ENDPOINT", "SEKRET"),
        ("STORAGE_ENDPOINT", "https://SEKRET:9000"),
        ("STORAGE_ENDPOINT", "http://u:SEKRET@storage:9000"),
        ("STORAGE_ENDPOINT", "http://SEKRET:9000/"),
        ("STORAGE_ENDPOINT", "http://SEKRET:port"),
        ("STORAGE_PUBLIC_URL", "http://SEKRET.test"),
        ("STORAGE_PUBLIC_URL", "https://SEKRET.test/music"),
        ("STORAGE_PUBLIC_URL", "https://SEKRET.test?x"),
        ("FRONTEND_ORIGIN", "http://SEKRET.test"),
        ("FRONTEND_ORIGIN", "https://SEKRET.test/"),
        ("API_ORIGIN", "http://SEKRET.test"),
        ("COMMS_API_URL", "https://SEKRET:8000"),
        ("COMMS_API_URL", "http://u:SEKRET@comms:8000"),
        ("STORAGE_PUBLIC_URL", "https://"),
        ("STORAGE_PUBLIC_URL", "https://files.test\nSEKRET"),
    ],
)
def test_a_value_that_is_no_address_stops_the_start_and_is_not_shown(
    name: str, value: str
) -> None:
    with pytest.raises(ValidationError, match=f"{name} (is not|names no)") as refused:
        Settings.model_validate({**GOOD, name: value})
    shown = "".join(traceback.format_exception(refused.value))
    assert "SEK" not in shown
    assert "RET" not in shown
