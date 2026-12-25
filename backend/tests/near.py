"""Two grids that are one, within what two machines may differ by."""

import re

SECONDS = 0.001
SHARE = 1e-4
MEASURES = 0.01


def _words(reasons: object) -> list[str]:
    """The reasons without their numbers: those are in ``measures``."""
    assert isinstance(reasons, list)
    return [re.sub(r"[\d.]+", "#", str(each)) for each in reasons]


def near(show: object, ours: object, at: str = "") -> None:
    """Every number of the show is ours: a second to a thousandth, a length of a beat, a
    bar or a phrase and the tempo to a ten-thousandth of itself, what the measure was to
    a hundredth of itself."""
    name = at.rpartition(".")[2]
    if name == "reasons":
        assert _words(show) == _words(ours), at
    elif isinstance(show, dict):
        assert isinstance(ours, dict)
        assert sorted(show) == sorted(ours), at
        for key, value in show.items():
            near(value, ours[key], f"{at}.{key}")
    elif isinstance(show, list):
        assert isinstance(ours, list)
        assert len(show) == len(ours), at
        for one, other in zip(show, ours, strict=True):
            near(one, other, at)
    else:
        a, b = float(str(show)), float(str(ours))
        most = SECONDS
        if ".measures" in at:
            most = MEASURES * max(abs(a), 1)
        elif name in ("bpm", "beatInterval", "barInterval", "phraseInterval"):
            most = SHARE * abs(a)
        elif name == "confidence":
            most = MEASURES
        assert abs(a - b) <= most, (at, a, b)
