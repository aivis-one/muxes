"""How the fly that leads the party speaks: ``settings.json`` beside this file, the one
place of these numbers. The screen is told those it needs (``app/mc/lines.py``).

- ``edges`` -- how far her jokes go: ``bold`` of so many are bold, ``sober`` -- none is
  about alcohol. ``paces`` -- the least and the most seconds from one line to the next.
  A new party has ``usual`` of both.
- ``prices`` -- what the owner pays for a line of each kind that a model wrote and the
  screen has shown, in interactives, whole ones.
- ``shown_most``, ``asked_most`` -- for one party, in all its life: the lines that are
  paid for, and the questions to the model, which the product pays for, whatever became
  of them.
- ``asked_at_once`` -- questions of all the parties that wait for an answer;
  ``answer_s`` -- how long one is waited for. ``params`` go to the model as they are:
  one that thinks before it answers needs room for that in ``max_tokens``.
  ``reasoning`` is the form of OpenRouter: with the address of a provider itself it has
  to go, or to be put in the provider's own."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType


@dataclass(frozen=True)
class Edge:
    bold: int
    of: int
    sober: bool


@dataclass(frozen=True)
class Settings:
    edges: Mapping[str, Edge]
    paces: Mapping[str, tuple[int, int]]
    prices: Mapping[str, int]
    shown_most: int
    asked_most: int
    asked_at_once: int
    answer_s: int
    params: Mapping[str, object]


def _read() -> Settings:
    text = Path(__file__).with_name("settings.json").read_text(encoding="utf-8")
    raw = json.loads(text)
    edges = {
        name: Edge(bold=each["bold"][0], of=each["bold"][1], sober=each["sober"])
        for name, each in raw.pop("edges").items()
    }
    paces = {name: (least, most) for name, (least, most) in raw.pop("paces").items()}
    return Settings(
        edges=MappingProxyType(edges),
        paces=MappingProxyType(paces),
        prices=MappingProxyType(raw.pop("prices")),
        params=MappingProxyType(raw.pop("params")),
        **raw,
    )


MC = _read()
