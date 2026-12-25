# From aivis-one/DJMUXES@822ef83: server/mc.py (its check of names)
"""The name of a track as the fly may say it before all the guests, and that of a guest.

A title and an artist are text of other people: of a file somebody uploaded. ``said``
gives the name with no address of a site, no telephone and no coarse word, on one line
and not longer than ``MOST``; or nothing, and the screen has a word of its own for that.

The same tables of words judge what a language model wrote (``app/mc/answer.py``), and
a few are for that alone: ``drinks``, ``is_machine``, ``is_russian``.

KNOWN CEILING: a coarse word is known by its spelling.
1. Mechanism: ``SWEARS`` holds the coarsest words of Russian and English by their
   beginnings; another word, or a disguise that is not undone in ``_words``, passes.
2. Status: acknowledged by design, as at the donor.
3. Card: none.
4. Trigger: such a name on a screen, told of by an owner.
5. Fix: the word, or the disguise, into the tables here, with a line in the test.
6. Rejected: a list of everything rude -- it hides honest songs, and the name stands on
   the strip of the screen all the same.
"""

import re
import unicodedata

MOST = 50
NAME_MOST = 20

LINK = re.compile(
    r"(?i)(?:https?://|www\.|t\.me/)[^\s\])}]*|\bt\s*\.\s*me\b|\bточка\s*(?:ру|ком|рф|орг)\b|"
    r"[\w-]+(?:\.[\w-]+)*\."
    r"(?:ru|su|com|net|org|me|io|xyz|info|online|site|top|club|tv|cc|gg|ly|biz|by|kz|ua"
    r"|рф|ру|ком|app|bet|pro|shop|store|live|link|fun|space|casino)\b(?:/[^\s\])}]*)?"
)
# Cyrillic letters that look Latin: an address with one of them is an address.
TWINS = str.maketrans("аеорсхукмт", "aeopcxykmt")
# "2026-2027" and "31.12.2026" are no telephone.
YEAR = re.compile(r"\b(?:\d\d?\.\d\d?\.)?(?:19|20)\d\d\b")
PHONE = re.compile(r"(?:\d[\s\-–—−().+/_|]{0,3}){7,}")

# The coarsest words only, by the start of a word: "хлеб", "оскорблять" and "мандарин"
# stay.
_PREFIX = (
    r"(?:за|по|на|вы|у|про|до|от|при|раз|рас|съ|въ|подъ|объ|разъ|отъ|пере|недо|из|ни"
    r"|не|о|а)?"
)
SWEARS = re.compile(
    r"^" + _PREFIX + r"ху(?:й|е[^р]|е$|я|ю|и)"
    r"|пизд|пезд"
    r"|^" + _PREFIX + r"ъ?еб(?:а|у|л|и|н|ы|е|ш|к|щ|ок|$)|долбоеб|мозгоеб"
    r"|^бля(?:$|д|т|х)"
    r"|^муд(?:ак|ач|ил|озв|охат)|^му?дач"
    r"|пид[оа]р|^педик(?!ю)|^пидр"
    r"|^сук(?:а|и|у|ой|ин|е)$|^суч(?:ка|ки|ку|ар|ий|ь)"
    r"|^г[ао]ндон|^шлюх|^залуп|^мандавош|^др[оа]чи|^говн"
    r"|^нигер|^нигг|^чурк(?:а|и|у|ами)?$|^хач(?:и|ей|ам)?$"
    r"|^жид(?:ы|ов|ам|яр.*|овск.*|овка)?$"
    r"|^хохл(?:ы|ов|ам|ушк.*|яц.*)$|^москал|^даун(?:ы|ов)?$|^дебил"
)
LATIN_SWEARS = re.compile(
    r"fuck|shit|bitch|cunt|nigg|faggot|asshole|^(?:na|po)?[hx][uy]{1,2}[yi]$|pizd"
    r"|^bl[iy]a[dt]|^suka$|^cyka$"
)
# Wider than the word itself: a good joke that is lost is replaced by a ready one.
DRINKS = re.compile(
    r"алкогол|^вин(?:о|а|у|ом|е|цо|ца|ц[ео]м|ишк.*|н.*)$|^вод(?:к|оч)|шампан|игрист"
    r"|^пив(?:о|а|у|ом|е|к.*|н.*|ас.*)$|коньяк|^виски|вискар|^ром(?:у|ом)?$"
    r"|^джин(?:а|у|ом)?$|текил|ликер|настойк|самогон|коктейл|мартини|просекк|^брют"
    r"|^сидр|портвейн|глинтвейн|абсент|бокал|рюм(?:к|оч)|фужер|стоп(?:к|оч|ар)|бутыл"
    r"|похмел|опохмел|бодун|рассол|трезв(?!он)|пьян|^пь(?:ю|ем|ет|ешь)|^пей|^пить"
    r"|выпи|выпе[йи]|выпь|^(?:на|под|раз|до)ли(?:в|т|л)|^(?:на|под|раз|до)лей"
    r"|^(?:на|с|про)?пи(?:л|ли|ла)$|^напи(?:в|т|л)|^тост(?!ер)|чока|чокне|градус|нажрал"
    r"|закус|собутыл|бухл|^бух(?:а|н|ой)|^хмел|захмел|перегар|спирт|^бар(?:е|мен.*)$"
)
MACHINE = re.compile(
    r"(?i)языков\w+ модел|нейросет|искусственн\w+ интеллект|\bии\b|ассистент"
    r"|\bпромпт|системн\w+ (?:сообщ|инструк)|моих? (?:правил|инструкци)"
    r"|(?:забы|игнор)\w* (?:все |свои |мои )*(?:правил|инструк)|\bизвините\b"
    r"|не могу (?:выполнить|помочь|написать|ответить)"
)
LOOKALIKES = str.maketrans("aeopcxykmtbu3064@$1!һҳүұυі", "аеорсхукмтвизобчасииххуууи")
FEWEST_SPELLED = 3
RUSSIAN = re.compile("[А-Яа-яЁё]")
FEWEST_RUSSIAN = 3
LONGEST_PIECE = 3

# Letters and signs that show nothing.
HOLLOW = "\u115f\u1160\u2800\u3164\uffa0"
NUMBER = re.compile(r"^\d\d?\.(?=[^\W\d])")  # "01.Space Oddity" is no address
INITIAL = re.compile(r"\b([A-ZА-ЯЁ])\.(?=[A-ZА-ЯЁ][a-zа-яё]{3})")  # nor is "Е.Белоусов"
EMPTY_BRACKETS = re.compile(r"[\[({]\s*[\])}]")


def _words(text: str) -> list[str]:
    """The words as a reader hears them: a word spelled out by letters, or cut by a
    mark, is whole again."""
    text = unicodedata.normalize("NFKC", text).lower().replace("ё", "е")
    text = "".join(c for c in text if unicodedata.category(c) not in ("Mn", "Cf"))
    tokens: list[str] = re.findall(r"[\w@$!*]+", text)
    words: list[str] = []
    spelled = ""
    for token in [*tokens, ""]:
        letter = token.strip("!")
        if len(letter) == 1 and not letter.isdigit():
            spelled += letter
            continue
        if len(spelled) >= FEWEST_SPELLED:
            words.append(spelled)
        spelled = ""
        words.append(token.strip("!_"))
    # In Latin letters only of short pieces: "Push-It" is honest.
    for chunk in text.split():
        pieces = re.split(r"[^\w@$!*]|_", chunk)
        whole = "".join(pieces).strip("!")
        short = max(map(len, pieces)) <= LONGEST_PIECE
        if short or re.search("[а-я]", chunk.lower()) or LATIN_SWEARS.match(whole):
            words.append(whole)
    # Short pieces, one of them a lone letter, are read together as well.
    for size in (2, 3):
        for i in range(len(tokens) - size + 1):
            some = tokens[i : i + size]
            lengths = [len(each) for each in some]
            whole = "".join(some)
            short = min(lengths) == 1 and max(lengths) <= LONGEST_PIECE
            if short and re.search("[а-я]", whole):  # not "U & I"
                words.append(whole)
    return words


def swears(text: str) -> bool:
    for word in _words(text):
        if LATIN_SWEARS.search(word):
            return True
        if not re.search(r"[а-я]|\d", word) and "@" not in word:
            continue
        cyrillic = word.translate(LOOKALIKES)
        forms = {cyrillic, re.sub(r"(.)\1+", r"\1", cyrillic)}
        if "*" in cyrillic:
            forms |= {cyrillic.replace("*", vowel) for vowel in "уияео"}
        if any(SWEARS.search(form) for form in forms):
            return True
    return False


def drinks(text: str) -> bool:
    """It is about alcohol, or may be."""
    for word in _words(text):
        if DRINKS.search(word) or DRINKS.search(re.sub(r"(.)\1+", r"\1", word)):
            return True
    return False


def plain(text: str) -> str:
    """For comparing: in small letters, and the two that are written for each other are
    one."""
    return text.lower().replace("ё", "е")


def is_russian(text: str) -> bool:
    """Of its letters more are Russian than all others together."""
    letters = [each for each in text if each.isalpha()]
    russian = len(RUSSIAN.findall(text))
    return russian >= FEWEST_RUSSIAN and 2 * russian > len(letters)


def is_machine(text: str) -> bool:
    """A model speaks of itself and of its orders, and not the fly."""
    return MACHINE.search(text) is not None


def unsafe(text: str) -> bool:
    """It may not be said."""
    plain = unicodedata.normalize("NFKC", text)
    # "casino . ru": no honest line has a space before its dot
    joined = re.sub(r"\s+([./])\s*", r"\1", plain)
    return (
        not text.isprintable()
        or LINK.search(joined) is not None
        or LINK.search(joined.lower().translate(TWINS)) is not None
        or "@" in plain
        or "#" in plain
        or PHONE.search(YEAR.sub("г", plain)) is not None
        or swears(text)
    )


def _visible(text: str) -> str:
    kept = (
        c
        for c in text
        if c not in HOLLOW and (c.isspace() or unicodedata.category(c)[0] != "C")
    )
    return " ".join("".join(kept).split())


def _clean(name: str) -> str:
    text = NUMBER.sub("", _visible(name.replace("_", " ")))
    text = LINK.sub(" ", INITIAL.sub(r"\1. ", text))
    return " ".join(EMPTY_BRACKETS.sub(" ", text).split()).strip(" -–—.")


def first_name(name: str) -> str:
    """The name of a guest as all the guests may see it: one word of what Telegram has,
    the first with a letter or a digit in it. ``""`` -- it may not be shown, or there is
    none: the brand has a word for that."""
    for word in _visible(name).split():
        if any(unicodedata.category(c)[0] in "LN" for c in word):
            return "" if unsafe(word) else word[:NAME_MOST]
    return ""


def said(artist: str, title: str) -> str:
    """The name to say, or ``""`` when nothing of it may be said."""
    name = _clean(title)
    if len(name) > MOST:
        name = name[: MOST - 1].rstrip() + "…"
    if not any(unicodedata.category(c)[0] in "LNS" for c in name) or unsafe(name):
        return ""
    whole = f"{_clean(artist)} — {name}"
    if whole.startswith(" ") or len(whole) > MOST or unsafe(whole):
        return name
    return whole
