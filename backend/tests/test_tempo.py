"""Which tracks are mixed on the beat, and the order that is made of that."""

import json
from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path
from random import Random

import pytest

from app.queue.arrange import CROWD, PATIENCE, Limit, arrange, chain
from app.queue.tempo import TOLERANCE, UNKNOWN, Tempo, joins, tempo_of

# The screen that mixes them has a test of its own by the same file.
SHARED = json.loads(Path(__file__).with_name("tempo_pairs.json").read_text("utf-8"))

BORDERS = {"inBorders": [1.0], "outBorders": [90.0]}


@pytest.mark.parametrize("pair", SHARED["pairs"], ids=lambda pair: pair["what"])
def test_the_rule_that_is_the_screens_too(pair: dict[str, float]) -> None:
    assert SHARED["tolerance"] == TOLERANCE
    assert joins(pair["leave"], pair["enter"]) is pair["joins"]


@pytest.mark.parametrize(
    ("grid", "tempo"),
    [
        ({"bpm": 124.5, **BORDERS}, Tempo(124.5, 124.5)),
        ({"bpm": 124, "inBorders": [], "outBorders": [90]}, Tempo(None, 124)),
        ({"bpm": 124, "inBorders": [1]}, Tempo(124, None)),
        (
            {
                "entry": {"bpm": 90, "inBorders": [1]},
                "exit": {"bpm": 130, "outBorders": [90]},
            },
            Tempo(90, 130),
        ),
        ({"reasons": ["no beat"], "confidence": 0.0}, UNKNOWN),
        (None, UNKNOWN),
        ({}, UNKNOWN),
        ([124], UNKNOWN),
        ({"entry": [1], "exit": "x"}, UNKNOWN),
        *(
            ({"bpm": bad, **BORDERS}, UNKNOWN)
            for bad in (0, -120, 1e300, 5, 401, float("nan"), "124", True, None)
        ),
    ],
)
def test_the_tempo_of_a_grid(grid: object, tempo: Tempo) -> None:
    assert tempo_of(grid, exact=True) == tempo
    assert tempo_of(grid, exact=False) == UNKNOWN


def donor(previous: float | None, tempos: Sequence[Tempo]) -> list[int]:
    """``arrange`` of aivis-one/DJMUXES@822ef83: server/app.py, as it is there."""
    left = dict(enumerate(tempos))
    partners = {
        i: sum(joins(one.leave, other.enter) for k, other in left.items() if k != i)
        for i, one in left.items()
    }
    order = []
    while left:
        fitting = [i for i, each in left.items() if joins(previous, each.enter)]
        pick = min(
            fitting or left,
            key=lambda i: (not left[i].enter, min(partners[i], CROWD)),
        )
        gone = left.pop(pick)
        previous = gone.leave
        order.append(pick)
        for i, each in left.items():
            partners[i] -= joins(each.leave, gone.enter)
    return order


def level(bpm: float) -> Tempo:
    return Tempo(bpm, bpm)


def sets(count: int, chance: Random) -> dict[str, list[Tempo]]:
    """The sets of the card, and three more."""

    def wide() -> float:
        return chance.uniform(90, 150)

    some = [level(wide()) for _ in range(count)]
    return {
        "one tempo": [level(124 + chance.random()) for _ in range(count)],
        "two far apart": [level(chance.choice((100, 128))) for _ in range(count)],
        "even from 90 to 150": some,
        "halves": [level(chance.choice((64, 87, 126, 128, 174))) for _ in range(count)],
        "none known": [UNKNOWN] * count,
        "one known": [level(124), *[UNKNOWN] * (count - 1)],
        "another at the end": [Tempo(wide(), wide()) for _ in range(count)],
        "a fifth unknown": [t if chance.random() > 0.2 else UNKNOWN for t in some],
        "a half unknown": [t if chance.random() > 0.5 else UNKNOWN for t in some],
    }


def share(tempos: Sequence[Tempo], order: Sequence[int]) -> float:
    pairs = pairwise(order)
    return sum(joins(tempos[a].leave, tempos[b].enter) for a, b in pairs) / (
        len(order) - 1
    )


def test_probe_MX_22_the_share_of_pairs(capsys: pytest.CaptureFixture[str]) -> None:
    lines = []
    for count, evenings in ((5, 200), (30, 60), (100, 20)):
        found: dict[str, list[list[float]]] = {}
        for seed in range(evenings):
            chance = Random(seed)  # noqa: S311
            for name, tempos in sets(count, chance).items():
                given = chance.sample(range(count), count)
                mine = arrange(None, given, tempos.__getitem__)
                theirs = [given[at] for at in donor(None, [tempos[i] for i in given])]
                assert sorted(mine) == sorted(given)
                # once arranged it is still, whatever of its beginning has sounded
                at = chance.randrange(count)
                rest = mine[at + 1 :]
                if len(rest) > 1:  # a better one, or the same
                    again = arrange(tempos[mine[at]].leave, rest, tempos.__getitem__)
                    assert again == rest or share(tempos, [mine[at], *again]) > share(
                        tempos, [mine[at], *rest]
                    )
                unknown = [i for i in given if tempos[i] == UNKNOWN]
                late = [mine.index(i) - given.index(i) for i in unknown]
                assert max(late, default=0) <= PATIENCE
                shares = [share(tempos, each) for each in (given, theirs, mine)]
                found.setdefault(name, []).append([*shares])
        for name, rows in found.items():
            chanced, theirs_, mine_ = (
                100 * sum(column) / evenings for column in zip(*rows, strict=True)
            )
            lines.append(
                f"{count:4} {name:20} chance {chanced:3.0f} "
                f"donor {theirs_:3.0f} ours {mine_:3.0f}"
            )
            assert mine_ >= theirs_ - (8 if "unknown" in name else 0)
    with capsys.disabled():
        print("\nof a hundred pairs join:\n" + "\n".join(lines))


def test_the_chain_is_the_donors() -> None:
    """Found by other means, for the price: the same track for track."""
    for seed in range(40):
        chance = Random(seed)  # noqa: S311
        for name, tempos in sets(chance.choice((2, 7, 40)), chance).items():
            if "known" not in name:
                assert chain(None, tempos) == donor(None, tempos)


def test_none_comes_back_too_soon() -> None:
    """Whatever the tempos: more than half of the others first."""
    for seed in range(300):
        chance = Random(seed)  # noqa: S311
        count, ahead = chance.randint(1, 25), chance.randint(0, 4)
        nths = chance.sample(range(100), count)
        others = (count + ahead - 1) // 2 + 1 if count + ahead > 1 else 0
        tempos = chance.choice(
            list(sets(count, chance).values()) if count > 1 else [[UNKNOWN]]
        )
        order = arrange(
            None, range(count), tempos.__getitem__, Limit(nths, others, ahead)
        )
        assert sorted(order) == list(range(count))
        for at, i in enumerate(order):
            since = {k for k in range(count) if nths[k] > nths[i]} | set(order[:at])
            assert len(since) + ahead >= others


def test_of_no_track_and_of_one() -> None:
    assert chain(120, []) == []
    assert arrange(120, [], lambda _: UNKNOWN) == []
    assert arrange(None, ["a"], lambda _: level(120)) == ["a"]
