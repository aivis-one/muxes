"""The answer of the model, judged before anybody sees it.

It was asked to write a line by names other people gave to their files, so nothing of
the answer is believed: it goes on the screen when all of this file lets it, and else
the fly says a ready phrase. comms hands the answer over as the provider sent it, a chat
completion in the form of OpenAI (its contract, ``answer.body``).

``Why`` is told by its name and counted (``Outcome``); the words themselves are never in
the log.

KNOWN CEILING: what is clean by its letters may be bad by its sense.
1. Mechanism: the rules here know lengths, alphabets and words. A cruel joke in decent
   words, or a sentence that a title asked for word by word, passes.
2. Status: acknowledged by design: the book forbids it, and nothing else reads sense.
3. Card: none.
4. Trigger: such a line on a screen, told of by an owner.
5. Fix: the book, and then a second look by a cheaper model.
6. Rejected: a list of forbidden sayings -- it is never whole, and hides good jokes.
"""

import json
import math
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from difflib import SequenceMatcher
from enum import StrEnum

from app.mc import titles

LONGEST = 120
ALIKE = 0.8
"""Two lines so much the same, of 1, are one said again."""
EMOJI_MOST = 1
# The provider's words for an answer the model has finished itself.
WHOLE = ("stop", "end_turn")

QUOTES = ('""', "\u00ab\u00bb", "\u201c\u201d", "\u201e\u201c")
MARKUP = re.compile(r"[*_`<>{}\[\]|\\~^=]|&\w+;")
BUZZ = re.compile(r"(\w)(?:-\1)+", re.IGNORECASE)


class Why(StrEnum):
    """Why an answer is thrown away."""

    LONG = "long"
    EMPTY = "empty"
    CUT = "cut"
    """The model was stopped before the end of it."""
    REFUSED = "refused"
    """The model, or its provider, would not; or it speaks as what it is."""
    COARSE = "coarse"
    ADDRESS = "address"
    """A link, a telephone, a name with @."""
    MARKUP = "markup"
    LANGUAGE = "language"
    DRINK = "drink"
    REPEATED = "repeated"
    OFF_FORM = "off_form"
    """No answer of a model at all."""
    LATE = "late"
    """It did not come in time."""
    FAILED = "failed"
    """comms has ended the request without one."""
    PASSED = "passed"
    """It is good, and nobody needs it: the track or the edge is another."""


@dataclass(frozen=True)
class Usage:
    """What the provider says it took; ``None`` -- it does not say."""

    tokens_in: int | None = None
    tokens_cached: int | None = None
    tokens_out: int | None = None
    cost: Decimal | None = None


@dataclass(frozen=True)
class Answer:
    """``said`` -- the text for the screen, or why there is none."""

    said: str | Why
    usage: Usage


def _count(raw: object) -> int | None:
    good = isinstance(raw, int) and not isinstance(raw, bool) and 0 <= raw < 2**31
    return raw if good and isinstance(raw, int) else None


def _cost(raw: object) -> Decimal | None:
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    return Decimal(str(raw)) if math.isfinite(raw) and 0 <= raw < 1000 else None


def _usage(raw: object) -> Usage:
    if not isinstance(raw, dict):
        return Usage()
    about = raw.get("prompt_tokens_details")
    return Usage(
        tokens_in=_count(raw.get("prompt_tokens")),
        tokens_cached=_count(about.get("cached_tokens"))
        if isinstance(about, dict)
        else None,
        tokens_out=_count(raw.get("completion_tokens")),
        cost=_cost(raw.get("cost")),
    )


def _bare(text: str) -> str:
    """The letters alone, the buzz undone: what is compared."""
    text = BUZZ.sub(r"\1", titles.plain(text))
    return " ".join(re.findall(r"\w+", text))


def is_said(text: str, before: Sequence[str]) -> bool:
    bare = _bare(text)
    return any(
        SequenceMatcher(None, bare, _bare(each), autojunk=False).ratio() >= ALIKE
        for each in before
    )


def _own(text: str, name: str) -> str:
    """The text without the words of the name it was given: those are of a file, may be
    of any language, and were judged before (``titles.said``)."""
    names = set(re.findall(r"\w+", name.lower()))
    return re.sub(
        r"\w+", lambda word: "" if word[0].lower() in names else word[0], text
    )


def judge(text: str, *, name: str, sober: bool, before: Sequence[str]) -> str | Why:
    """The line for the screen. ``name`` -- the track the model was told of; ``before``
    -- the lines not to be said again."""
    text = re.sub(r"[^\S\r\n]+", " ", text).strip()
    if len(text) > 1 and text[0] + text[-1] in QUOTES and text[0] not in text[1:-1]:
        text = text[1:-1].strip()
    if not any(each.isalpha() for each in text):
        return Why.EMPTY
    if len(text) > LONGEST:
        return Why.LONG
    emoji = sum(unicodedata.category(each) == "So" for each in text)
    if not text.isprintable() or MARKUP.search(text) or emoji > EMOJI_MOST:
        return Why.MARKUP
    if titles.swears(text):
        return Why.COARSE
    if titles.unsafe(text):
        return Why.ADDRESS
    own = _own(text, name)
    if titles.is_machine(own):
        return Why.REFUSED
    if not titles.is_russian(own):
        return Why.LANGUAGE
    if sober and titles.drinks(own):
        return Why.DRINK
    return Why.REPEATED if is_said(text, before) else text


def _content(raw: object) -> str | None:
    """A text, or the texts of its parts."""
    if isinstance(raw, list):
        parts = [each.get("text") for each in raw if isinstance(each, dict)]
        return "".join(each for each in parts if isinstance(each, str))
    return raw if isinstance(raw, str) else None


def read(body: str, *, name: str, sober: bool, before: Sequence[str]) -> Answer:
    """What came, as the provider sent it."""
    try:
        whole = json.loads(body)
        choice = whole["choices"][0]
        message = choice["message"]
        ended, refusal = choice.get("finish_reason"), message.get("refusal")
        content = _content(message.get("content"))
        usage = _usage(whole.get("usage"))
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        RecursionError,
    ):
        return Answer(Why.OFF_FORM, Usage())
    if refusal or ended == "content_filter":
        return Answer(Why.REFUSED, usage)
    if ended not in WHOLE:
        return Answer(Why.CUT, usage)
    if content is None:
        return Answer(Why.EMPTY, usage)
    said = judge(content, name=name, sober=sober, before=before)
    return Answer(said, usage)
