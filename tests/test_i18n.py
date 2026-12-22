"""Russian and English: texts, language of the settings, messages in the chosen language."""
import json
import re
import string
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import carbot
from carbot.i18n import TEXTS, lang_of, seller, system_lang, t
from carbot.money import FALLBACK
from carbot.prefs import default_prefs, dump, load, parse_prefs, to_wire
from carbot.telegram import caption, plain

CYRILLIC = re.compile(r"[А-Яа-яЁё]")


# ---------- texts ----------

def test_every_text_has_both_languages_with_the_same_placeholders():
    def fields(text):
        return {name for _, name, _, _ in string.Formatter().parse(text) if name}

    for key, (ru, en) in TEXTS.items():
        assert ru.strip() and en.strip() and fields(ru) == fields(en) and not CYRILLIC.search(en), key
    assert t("en", "km", km=5) == "5 km" and t("ru", "km", km=5) == t("de", "km", km=5) == "5 км"


def test_there_are_no_unused_texts():
    code = "".join(p.read_text(encoding="utf-8") for p in Path(carbot.__file__).parent.rglob("*.py")
                   if p.name != "i18n.py")
    built = re.compile(r"mark_|seller_|sum_auc_dmg_|sum_auc_when_")  # keys made from a value
    assert [key for key in TEXTS if f'"{key}"' not in code and f"'{key}'" not in code and not built.match(key)] == []


@pytest.mark.parametrize("code, lang", [
    ("ru", "ru"), ("uk", "ru"), ("be", "ru"), ("kk", "ru"), ("ru-RU", "ru"), ("UK", "ru"), ("en", "en"),
    ("en-US", "en"), ("de", "en"), ("ar", "en"), ("zh_hans", "en"), (None, "ru"), ("", "ru"), (5, "ru")])
def test_language_of_the_browser(code, lang):
    assert lang_of(code) == lang


@pytest.mark.parametrize("platform, code, lang", [
    ("win32", 0x0419, "ru"), ("win32", 0x0422, "ru"), ("win32", 0x0409, "en"), ("win32", 0x0407, "en"), ("win32", 0, "en"),
    ("linux", "ru_RU.UTF-8", "ru"), ("linux", "en_US.UTF-8", "en"), ("darwin", "C", "en"), ("linux", "", "en")])
def test_language_of_the_computer(monkeypatch, platform, code, lang):
    kernel = SimpleNamespace(GetUserDefaultUILanguage=lambda: code)
    monkeypatch.setattr("carbot.i18n.ctypes.windll", SimpleNamespace(kernel32=kernel), raising=False)
    monkeypatch.setattr("carbot.i18n.sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr("carbot.i18n.os.getenv", lambda name: code if name == "LANG" else None)
    assert system_lang() == lang


def test_kinds_of_sellers_are_translated_and_names_are_not():
    assert [seller(x, "ru") for x in ("owner", "dealer", "private")] == ["Владелец", "Дилер", "Частник"]
    assert seller("dealer", "en") == "Dealer" and seller("Example Motors", "ru") == "Example Motors"


# ---------- settings ----------

def test_language_is_a_part_of_the_settings(catalog):
    assert default_prefs(catalog).lang == "ru" and default_prefs(catalog, "en").lang == "en"
    english = parse_prefs({"b": {"ferrari": "*"}, "lang": "en", "cur": "USD"}, catalog)
    assert to_wire(english)["lang"] == "en" and load(dump(english), catalog) == english
    for bad in ("de", "EN", "", 1, None, ["en"], True, {"x": 1}):  # the other settings are not lost
        assert parse_prefs({"lang": bad, "cur": "USD", "b": {"ferrari": "*"}}, catalog) == replace(english, lang="ru")


# ---------- messages ----------

@pytest.fixture
def korean(car):
    return replace(car, site="encar", currency="KRW", price=50_000_000, price_aed=130_000, seller="dealer",
                   location="Seoul")


def test_english_message(car):
    posted = datetime.fromtimestamp(car.created_at)  # local time of this computer
    lines = caption(car, "new", None, "USD", None, "en").splitlines()
    assert lines == ["<b>🆕 New listing</b>", "<b>Ferrari SF90</b>", "", "💰 <b>$272 294</b> (1 000 000 AED)",
                     "🚗 Ferrari SF90 Stradale · 2023 · 10 200 km · GCC Specs", "👤 Owner", "📍 Dubai, Al Quoz, Area",
                     f"🕒 Posted {posted.day} Nov 2023 {posted:%H:%M}", "",
                     '<a href="https://example.test/car/123">Open on dubizzle</a>']
    assert "<b>📉 Price drop</b>" in caption(car, "price_drop", 1_200_000, lang="en")
    assert "<b>📋 Latest listing</b>" in caption(car, "latest", lang="en")
    assert "💰 <b>price not listed</b>" in caption(replace(car, price=None), "new", lang="en")


def test_russian_message(car, korean):
    posted = datetime.fromtimestamp(car.created_at)
    text = caption(car, "new")
    assert "🆕 Новое объявление" in text and "👤 Владелец" in text and "10 200 км" in text
    assert f"🕒 размещено {posted:%d.%m.%Y %H:%M}" in text and "Открыть на dubizzle" in text and "$" not in text
    assert "цена не указана" in caption(replace(car, price=None), "new", None, "USD")
    text = caption(korean, "new")
    assert "🇰🇷 Encar" in text.splitlines()[0] and "📍 Корея, Seoul" in text and "👤 Дилер" in text
    assert "📍 Korea, Seoul" in caption(korean, "new", lang="en")


def test_price_in_the_chosen_currency(car, korean):
    rates = {**FALLBACK, "KRW": 0.0025, "JPY": 0.025, "CAD": 2.5}

    def price(one, currency, old=None):
        return next(line for line in caption(one, "new", old, currency, rates).splitlines() if line.startswith("💰"))

    # dubizzle: the chosen currency first, dirhams in brackets
    assert price(car, "KRW") == "💰 <b>400 000 000 ₩</b> (1 000 000 AED)" and price(car, "AED") == "💰 <b>1 000 000 AED</b>"
    assert price(car, "CAD", 1_200_000) == "💰 <s>C$480 000</s> → <b>C$400 000</b> (1 000 000 AED)"
    # other sites: the price on the site first, then roughly in the chosen currency
    assert price(korean, "JPY") == "💰 <b>50 000 000 ₩</b> (≈ 5 200 000 ¥)"
    assert price(korean, "KRW") == "💰 <b>50 000 000 ₩</b>"
    assert price(korean, "AED", 60_000_000) == "💰 <s>60 000 000 ₩</s> → <b>50 000 000 ₩</b> (≈ 130 000 AED)"


def test_message_for_the_console_has_no_tags(car):
    text = plain(caption(replace(car, title="A <b> & B"), "price_drop", 1_200_000, lang="en"))
    assert "A <b> & B" in text and "1 200 000 AED → 1 000 000 AED" in text
    assert text.endswith("Open on dubizzle: https://example.test/car/123") and "&amp;" not in text


@pytest.mark.asyncio
async def test_service_messages_use_the_saved_language(runner, choose):
    await runner.notify("site_down", name="Encar")
    choose(lang="en")
    await runner.notify("site_down", name="Encar")
    runner.down_cycles = 1
    await runner.next_pause(0, 0.0)
    russian, english, down = runner.tg.notices
    assert russian.startswith("⚠️ Encar не отвечает") and english.startswith("⚠️ Encar does not answer")
    assert "asking for a check" in down and not CYRILLIC.search(english + down)


def test_settings_in_the_database_are_plain_json(runner, choose):
    choose(lang="en", cur="USD")
    assert json.loads(runner.store.get_meta("prefs"))["lang"] == "en"
