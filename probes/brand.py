"""The brand the probes run with: ``MUXES_BRAND``, the directory CI clones it to."""

import json
import os
from pathlib import Path


def brand() -> Path:
    return Path(os.environ["MUXES_BRAND"])


def word(key: str) -> str:
    """What a person reads under this name."""
    ui = brand() / "texts" / "ui" / "ru.json"
    return str(json.loads(ui.read_text(encoding="utf-8"))[key])
