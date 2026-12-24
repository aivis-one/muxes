# From VELO2026-app/velo@d69f121: backend/app/core/storage_registry.py
"""The registry of the storage, typed and checked: ``storage_registry.yaml``.

The job that prepares the storage reads the same file. It is checked strictly:
an unknown or a missing field, a key written twice, a value of another shape is
a ``RegistryError``, never a default. Nothing here talks to the storage.
"""

import re
from collections.abc import Hashable, Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

REGISTRY_PATH = Path(__file__).with_name("storage_registry.yaml")

# S3's names of buckets, narrowed to what is used: no dots.
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]")
_ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
_ACTION = re.compile(r"s3:[A-Za-z]+")


class RegistryError(ValueError):
    """The registry has not the shape this module requires."""


class _UniqueKeyLoader(yaml.SafeLoader):
    """A mapping key written twice is refused: YAML keeps the last in silence."""

    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict[Hashable, object]:
        keys = [self.construct_object(key, deep=True) for key, _ in node.value]
        twice = sorted({str(key) for key in keys if keys.count(key) > 1})
        if twice:
            raise RegistryError(f"written twice: {twice}")
        return super().construct_mapping(node, deep=deep)


@dataclass(frozen=True)
class ServiceKey:
    """One service key: its name, the variable of its secret, its rights."""

    name: str
    secret_env: str
    actions: tuple[str, ...]


@dataclass(frozen=True)
class Registry:
    """Bucket -> days of its lifecycle rule (``None``: no rule); the keys."""

    buckets: Mapping[str, int | None]
    keys: tuple[ServiceKey, ...]

    def key_of(self, secret_env: str) -> str:
        """The name of the key whose secret is in ``secret_env``."""
        for key in self.keys:
            if key.secret_env == secret_env:
                return key.name
        raise RegistryError(f"no service key has its secret in {secret_env}")


def _fields(where: str, raw: object, *names: str) -> list[object]:
    """The values of exactly ``names`` of a mapping, in their order."""
    if not isinstance(raw, dict):
        raise RegistryError(f"{where}: not a mapping")
    if set(raw) != set(names):
        raise RegistryError(
            f"{where}: has {sorted(map(str, raw))}, not {sorted(names)}"
        )
    return [raw[name] for name in names]


def _named(where: str, raw: object) -> list[tuple[str, object]]:
    """The entries of a mapping that is not empty, by names of the S3 form."""
    if not isinstance(raw, dict) or not raw:
        raise RegistryError(f"{where}: not a mapping with an entry")
    found: list[tuple[str, object]] = []
    for name, entry in raw.items():
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise RegistryError(f"{where}: {name!r} is not a name")
        found.append((name, entry))
    return found


def _days(where: str, raw: object) -> int | None:
    (days,) = _fields(where, raw, "expire_days")
    if days is None:
        return None
    if type(days) is not int or days < 1:  # `true` is no day
        raise RegistryError(f"{where}: expire_days is null or a whole day")
    return days


def _key(name: str, raw: object) -> ServiceKey:
    where = f"service_keys.{name}"
    env, actions = _fields(where, raw, "secret_env", "actions")
    if not isinstance(env, str) or not _ENV_NAME.fullmatch(env):
        raise RegistryError(f"{where}: secret_env is not the name of a variable")
    if not isinstance(actions, list) or not actions:
        raise RegistryError(f"{where}: actions are not a list with an entry")
    if not all(isinstance(each, str) and _ACTION.fullmatch(each) for each in actions):
        raise RegistryError(f"{where}: actions are not all s3:<Action>")
    return ServiceKey(name=name, secret_env=env, actions=tuple(actions))


def parse_registry(text: str) -> Registry:
    """The registry of the YAML ``text``."""
    # The loader is SafeLoader with one refusal more.
    raw: object = yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506
    buckets, keys = _fields("registry", raw, "buckets", "service_keys")
    found = tuple(_key(name, entry) for name, entry in _named("service_keys", keys))
    if len({key.secret_env for key in found}) != len(found):
        raise RegistryError("service_keys: two keys have their secret in one variable")
    return Registry(
        buckets={
            name: _days(f"buckets.{name}", entry)
            for name, entry in _named("buckets", buckets)
        },
        keys=found,
    )


def load_registry() -> Registry:
    """The registry shipped with this code."""
    return parse_registry(REGISTRY_PATH.read_text(encoding="utf-8"))
