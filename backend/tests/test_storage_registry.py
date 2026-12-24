"""The registry of the storage: what is shipped, and what is refused."""

import pytest

from app.core.storage import BUCKET, SECRET_ENV
from app.core.storage_registry import (
    REGISTRY_PATH,
    RegistryError,
    load_registry,
    parse_registry,
)


def test_the_registry_is_one_closed_bucket_and_one_key() -> None:
    """Written out here: no rule of lifecycle -- it would delete the music --
    and a key that makes no bucket and changes no right."""
    registry = load_registry()
    assert dict(registry.buckets) == {"music": None}
    assert set(registry.buckets) == {BUCKET}
    assert registry.key_of(SECRET_ENV) == "muxes-app"
    (key,) = registry.keys
    assert set(key.actions) == {
        "s3:GetObject",
        "s3:PutObject",
        "s3:DeleteObject",
        "s3:ListBucket",
    }
    with pytest.raises(RegistryError, match="no service key"):
        registry.key_of("ANOTHER")


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("expire_days: null", "expire_days: 0", "null or a whole day"),
        ("expire_days: null", "expire_days: true", "null or a whole day"),
        ("expire_days: null", "expires: null", "has \\['expires'\\]"),
        (
            "expire_days: null",
            "expire_days: null\n    more: 1",
            "\\['expire_days', 'more'\\]",
        ),
        ("  music:", "  Music:", "is not a name"),
        ("  music:", "  m:", "is not a name"),
        ("buckets:", "bucket:", "registry: has"),
        ("STORAGE_SECRET_KEY", "storage", "name of a variable"),
        ("- s3:GetObject", "- GetObject", "not all s3:"),
        ("- s3:GetObject", "- 7", "not all s3:"),
        ("service_keys:", "buckets:", "written twice: \\['buckets'\\]"),
    ],
)
def test_another_shape_is_refused(old: str, new: str, said: str) -> None:
    text = REGISTRY_PATH.read_text(encoding="utf-8")
    assert text.count(old) >= 1
    with pytest.raises(RegistryError, match=said):
        parse_registry(text.replace(old, new, 1))


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("", "registry: not a mapping"),
        ("buckets: {}\nservice_keys: {}\n", "not a mapping with an entry"),
        (
            "buckets: {bbb: {expire_days: 3}}\nservice_keys:\n"
            "  kk1: {secret_env: A, actions: []}\n",
            "not a list with an entry",
        ),
        (
            "buckets: {bbb: {expire_days: 3}}\nservice_keys:\n"
            "  kk1: {secret_env: A, actions: [s3:X]}\n"
            "  kk2: {secret_env: A, actions: [s3:X]}\n",
            "in one variable",
        ),
    ],
    ids=["empty", "nothing", "no-actions", "one-variable"],
)
def test_an_empty_or_a_doubled_registry_is_refused(text: str, said: str) -> None:
    with pytest.raises(RegistryError, match=said):
        parse_registry(text)
