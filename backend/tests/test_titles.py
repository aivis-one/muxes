"""The names of tracks as the fly may say them: text of other people."""

import time

import pytest

from app.mc.titles import MOST, said


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Королева красоты", "Королева красоты"),
        ("  Две\n строки\t", "Две строки"),
        ("01.Space_Oddity", "Space Oddity"),
        ("Е.Белоусов", "Е. Белоусов"),
        ("<b>Жирная</b> &amp;", "<b>Жирная</b> &amp;"),  # text, and it stays text
        ("Песня (www.example.com)", "Песня"),
        ("Песня [ mp3.example.ru ] ремикс", "Песня ремикс"),
        ("https://example.com/песня", ""),
        ("Песня (https://example.com/a?b=c)", "Песня"),
        ("example.com/a Песня", "Песня"),
        ("кaзино . ru", ""),
        ("казино . рф", ""),
        ("t.mе/party", ""),  # a Cyrillic letter in it
        ("пишите @somebody", ""),
        ("Звони 8 (900) 000-00-00", ""),
        ("+7.900.000.00.00", ""),
        ("Хиты 2026-2027", "Хиты 2026-2027"),
        ("Вечер 31.12.2026", "Вечер 31.12.2026"),
        ("7 40", "7 40"),
        ("", ""),
        ("   ", ""),
        ("...", ""),
        ("\u3164\u2800", ""),
        ("\u200b\u202e", ""),
        ("Имя\u202eфайла", "Имяфайла"),  # nothing turns the line round
        ("🎄🎅", "🎄🎅"),
        ("حبيبي يا نور العين", "حبيبي يا نور العين"),
        ("愛", "愛"),
    ],
)
def test_probe_MX_14_the_names_of_others(title: str, name: str) -> None:
    assert said("", title) == name


@pytest.mark.parametrize(
    "title",
    [
        "хуй",
        "Песня про ХУЙ",
        "х у й",
        "х-у-й",
        "ху_й",
        "ху|й",
        "х.у.й",
        "ху й",
        "хууууй",
        "xyй",  # two Latin letters
        "xуй",
        "х\u0443\u0301й",  # a stress over the letter
        "х\u200bуй",  # a letter of no width
        "ＸＵＹ",
        "п1здец",
        "пи3дец",
        "б л я д ь",
        "п и з д а",
        "бл@дь",
        "п*здец",
        "заебись",
        "cyka",
        "suka",
        "f-u-c-k",
        "fuc-king",
        "What the FUCK",
        "сука",
        "мудак",
        "пид0р",
    ],
)
def test_a_coarse_word_is_seen_through_its_disguise(title: str) -> None:
    assert said("", title) == ""


@pytest.mark.parametrize(
    "title",
    [
        "Хлеб и вода",
        "Мандарин",
        "Не оскорблять",
        "Сукно",
        "Употреблять",
        "Художник, что рисует дождь",
        "Колебания",
        "Небеса",
        "Учебный год",
        "Команда",
        "Сабля",
        "Рубля",
        "Застрахуй",
        "Push-It",
        "Music-until-dawn",
        "U & I",
        "Yi",
        "Husky",
        "Ребёнок",
        "Потребитель",
        "Мебель",
    ],
)
def test_an_honest_word_stays(title: str) -> None:
    assert said("", title) == title


@pytest.mark.parametrize(
    ("artist", "title", "name"),
    [
        ("Группа", "Песня", "Группа — Песня"),
        ("А" * 24, "Б" * 23, f"{'А' * 24} — {'Б' * 23}"),  # fifty letters
        ("А" * 24, "Б" * 24, "Б" * 24),
        ("", "Песня", "Песня"),
        ("...", "Песня", "Песня"),
        ("Группа", "", ""),
        ("сука", "Песня", "Песня"),
        ("Группа", "сука", ""),
        ("ху", "й", "й"),  # each is honest, and together they are not
        ("@somebody", "Песня", "Песня"),
        ("", "Б" * 50, "Б" * 50),
        ("", "Б" * 300, "Б" * 49 + "…"),
        ("", "Слово " * 40, "Слово " * 8 + "С…"),
    ],
)
def test_the_artist_is_named_where_there_is_room(
    artist: str, title: str, name: str
) -> None:
    found = said(artist, title)
    assert found == name
    assert len(found) <= MOST


@pytest.mark.parametrize("piece", ["а", "a-", "1 ", "a.", "ёб ", "(", "0.", "🎄", "*"])
def test_no_name_holds_the_stream_up(piece: str) -> None:
    """The longest the database keeps, four of them in a snapshot."""
    name = (piece * 200)[:200]
    begun = time.perf_counter()
    said(name, name)
    assert time.perf_counter() - begun < 0.05
