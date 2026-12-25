"""How a party looks on the screen: a look, which is a pair of the flies and the scene,
and a programme of the light.

The names are the screen's own (``frontend/src/screen/show/skins``). They stand here in
``looks.json``, and a test of the frontend holds the two alike, in names, pairs and
order (``frontend/src/looks.spec.ts``): the screen passes by a name it does not know,
and nobody would see that they differ. The first of each is a new party's."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType


@dataclass(frozen=True)
class Look:
    flies: str
    scene: str


def _read() -> tuple[Mapping[str, Look], tuple[str, ...]]:
    text = Path(__file__).with_name("looks.json").read_text(encoding="utf-8")
    raw = json.loads(text)
    looks = {name: Look(**pair) for name, pair in raw["looks"].items()}
    return MappingProxyType(looks), tuple(raw["lights"])


LOOKS, LIGHTS = _read()
