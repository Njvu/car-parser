"""Settings of the person who runs the program and the "Send latest" button."""
import asyncio
import json
from dataclasses import replace

import pytest

from carbot.prefs import PrefsError, default_prefs, dump, to_wire
from carbot.user import LAST_COOLDOWN, LAST_GAP, LAST_TOTAL, User
from helpers import FakeTelegram, dumps


@pytest.fixture
def latest(car):
    return {"ferrari": [replace(car, id=100 + i, title=f"Ferrari {i}") for i in range(8)],
            "encar:ferrari": [replace(car, id="kr", site="encar", created_at=car.created_at + 60)],
            "bugatti": [replace(car, id=300, title="Bugatti <Chiron>")]}


@pytest.fixture
def naps(monkeypatch):
    out = []

    async def nap(seconds):
        out.append(seconds)

    monkeypatch.setattr("carbot.user.asyncio.sleep", nap)
    return out


@pytest.fixture
def user(store, catalog, latest, naps):
    return User(store, catalog, latest, FakeTelegram(), ["42"])


def test_saved_settings_survive_a_restart(user, store, catalog):
    assert user.prefs() == default_prefs(catalog)
    prefs = user.save(dumps({"cur": "USD", "lang": "en", "b": {"ferrari": "*"}}))
    assert user.prefs() == prefs == User(store, catalog).prefs()
    store.set_meta("prefs", "{broken")
    assert User(store, catalog).prefs() == default_prefs(catalog)


def test_missing_language_and_auction_filter_are_kept(user):
    user.save(dumps({"lang": "en", "b": {"ferrari": "*"}, "auc": {"b": {"bugatti": "*"}, "src": ["iaai"]}}))
    prefs = user.save(dumps({"cur": "USD", "b": {"porsche": "*"}}))
    assert prefs.lang == "en" and set(prefs.brands) == {"porsche"} and prefs.auc.sources == {"iaai"}
    assert set(prefs.auc.brands) == {"bugatti"}


def test_auction_filter_is_saved_without_the_rest(user):
    user.save(dumps({"cur": "USD", "paused": True, "b": {"ferrari": "*"}}))
    before = to_wire(user.prefs())
    after = to_wire(user.save_auctions({"b": {"bugatti": "*"}}))
    assert after["auc"]["b"] == {"bugatti": "*"}
    assert {**after, "auc": 0} == {**before, "auc": 0}


def test_wrong_settings_are_refused_and_nothing_changes(user):
    user.save(dumps({"cur": "USD", "lang": "en"}))
    before = user.saved
    for bad in ("{", "[]", "[" * 5000, "x" * 20_000, dumps({"cur": "RUB"})):
        with pytest.raises(PrefsError):
            user.save(bad)
    with pytest.raises(PrefsError):
        user.save_auctions({"pmin": 10, "pmax": 5})
    assert user.saved == before
    assert user.error_lang(dumps({"lang": "ru"})) == "ru" and user.error_lang("{") == "en"
    assert user.error_lang(dumps({"lang": "de"})) == "en"


def test_language_guess_does_not_count_as_saved_settings(user, store, catalog):
    user.greet("en")
    user.greet("xx")
    assert user.prefs().lang == "en" and user.saved is None and User(store, catalog).prefs().lang == "en"
    user.save(dumps({"lang": "ru"}))
    user.greet("en")
    assert user.prefs().lang == "ru"


def ids(user):
    user.last_at = float("-inf")
    return [car.id for car in user.pick_last()[0]]


def test_latest_car_of_every_chosen_brand_in_the_order_of_the_list(user, latest, car):
    assert ids(user) == [100, 300]
    user.save(dumps({"my": ["bugatti", "ferrari"], "b": {"ferrari": "*", "bugatti": "*"}}))
    assert ids(user) == [300, 100]
    user.save(dumps({"b": {"ferrari": "*"}, "sites": ["dubizzle", "encar"]}))
    assert ids(user) == ["kr"]  # the newest of all chosen sites
    latest["ferrari"] = [replace(car, id=1, city="abudhabi"), replace(car, id=2, city="dubai")]
    user.save(dumps({"b": {"ferrari": "*"}, "city": "dubai"}))
    assert ids(user) == [2]


def test_number_of_cars_in_one_go_is_limited(user, catalog, latest, car):
    for i in range(LAST_TOTAL + 5):
        catalog.brands[f"b{i}"] = replace(catalog.brands["ferrari"], slug=f"b{i}")
        latest[f"b{i}"] = [replace(car, id=i)]
    user.saved = dump(replace(user.prefs(), brands={f"b{i}": ("*", frozenset()) for i in range(LAST_TOTAL + 5)},
                              mine=tuple(f"b{i}" for i in range(LAST_TOTAL + 5))))
    assert len(ids(user)) == LAST_TOTAL


def test_reasons_why_nothing_was_sent(user, latest, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr("carbot.user.time.monotonic", lambda: clock[0])
    assert user.pick_last()[1] == ""
    assert user.pick_last() == ([], "last_too_often")
    clock[0] += LAST_COOLDOWN + 1
    user.save(dumps({"b": {"porsche": "*"}}))
    assert user.pick_last() == ([], "last_nothing")
    latest.clear()
    assert user.pick_last() == ([], "last_not_ready")
    user.chats = []
    assert not user.telegram and user.pick_last() == ([], "last_no_telegram")


@pytest.mark.asyncio
async def test_sending_uses_the_saved_language_and_currency(user, naps):
    user.save(dumps({"b": {"ferrari": "*", "bugatti": "*"}, "cur": "USD", "lang": "en"}))
    assert await user.send_last(user.pick_last()[0]) == 2
    assert user.tg.ids == [100, 300] and naps == [LAST_GAP] and user.tg.notices == []
    text = user.tg.sent[1][2]
    assert "Latest listing" in text and "$" in text and "Bugatti &lt;Chiron&gt;" in text


@pytest.mark.asyncio
async def test_failed_sending_is_reported_in_the_chat(user, caplog):
    user.tg.dead = {"42"}
    user.send_last_later(user.pick_last()[0])
    await asyncio.gather(*user.sending)
    assert user.tg.notices == ["Отправил 0 из 2, остальные не прошли. Попробуйте ещё раз."]

    async def broken(*args):
        raise RuntimeError("no network")

    user.tg.send, user.last_at = broken, float("-inf")
    user.send_last_later(user.pick_last()[0])
    await asyncio.gather(*user.sending, return_exceptions=True)
    await asyncio.sleep(0)
    assert not user.sending and "latest cars were not sent: no network" in caplog.text


def test_settings_are_one_record_in_the_database(user, store):
    user.save(dumps({"cur": "JPY"}))
    assert json.loads(store.get_meta("prefs"))["cur"] == "JPY"
