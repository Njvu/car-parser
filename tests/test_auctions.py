"""Lots in the database, the loop of an auction, the list for the app."""
import asyncio
import json
import sys
import types

import pytest

import carbot.main as main
from carbot.auctions import (AUCTION_SOURCES, ENDED_GRACE, GONE_AFTER, LIVE_WINDOW, MAX_AGE, AuctionSource, Lot,
                             source_name)
from carbot.main import clean_lot, make_auctions, parse_auctions
from carbot.store import sale_time
from carbot.user import User
from carbot.webapi import WebApi
from helpers import NOW

DAY = 24 * 3600
PAST = LIVE_WINDOW + 60  # started so long ago that the sale is over
OWN = {"host": "127.0.0.1:8080"}


def lot(lot_id, brand="ferrari", sale_at=0, source="copart", **kw):
    return Lot(source=source, lot_id=str(lot_id), brand_slug=brand, title=kw.pop("title", f"Lot {lot_id}"),
               sale_at=sale_at, **kw)


def shown(store, *brands, now=NOW, **kw):
    return [item["lot_id"] for item in store.active_lots(brands or ["ferrari"], now=now, **kw)]


# ---------- database ----------

def test_known_lot_is_updated_and_keeps_the_day_it_was_found(store):
    assert store.keep_lots([lot(1, bid=100), lot(2)], now=NOW) == 2
    assert store.keep_lots([lot(1, bid=500), lot(3)], now=NOW + 60) == 1
    first_seen, last_seen, data = store.db.execute(
        "SELECT first_seen, last_seen, data FROM auctions WHERE lot_id = '1'").fetchone()
    assert (first_seen, last_seen) == (NOW, NOW + 60) and json.loads(data)["bid"] == 500
    assert store.keep_lots([lot(1, source="iaai")], now=NOW) == 1  # the same number at another auction


def test_active_lots_the_nearest_sale_first(store):
    store.keep_lots([lot("later", sale_at=NOW + 2 * DAY), lot("ended", sale_at=NOW - PAST),
                     lot("soon", sale_at=NOW + 3600), lot("undated-old")], now=NOW - 2 * DAY)
    store.keep_lots([lot("undated-old"), lot("undated"), lot("p", brand="porsche", sale_at=NOW + 10)],
                    now=NOW - GONE_AFTER + 60)
    store.keep_lots([lot("removed")], now=NOW - GONE_AFTER - 1)  # no date and not listed any more
    store.keep_lots([lot("ancient", sale_at=NOW + DAY)], now=NOW - MAX_AGE - 1)
    assert shown(store) == ["soon", "later", "undated", "undated-old"] and store.count_lots(["ferrari"], now=NOW) == 4
    assert shown(store, "ferrari", "porsche", limit=2) == ["p", "soon"]
    assert shown(store, "ferrari", keep=lambda x: x["sale_at"] > 0, limit=5) == ["soon", "later"]
    assert store.count_lots(["ferrari", "porsche", "porsche"], now=NOW) == 5
    assert store.active_lots([], now=NOW) == [] and store.count_lots([], now=NOW) == 0
    assert shown(store, sources=[]) == [] and shown(store, sources=["iaai"]) == []
    assert store.active_lots(["ferrari"], now=NOW)[0] == {**lot("soon").wire(), "sale_at": NOW + 3600}


def test_lot_stays_while_the_sale_is_running(store):
    store.keep_lots([lot("running", sale_at=NOW)], now=NOW - DAY)
    assert shown(store, now=NOW + LIVE_WINDOW - 1) == ["running"] and shown(store, now=NOW + LIVE_WINDOW) == []


def test_old_lots_are_deleted(store):
    over = NOW - LIVE_WINDOW - ENDED_GRACE
    store.keep_lots([lot("ancient", sale_at=NOW + DAY)], now=NOW - MAX_AGE - 1)
    store.keep_lots([lot("removed")], now=NOW - GONE_AFTER - 1)
    store.keep_lots([lot("listed")], now=NOW - 60)
    store.keep_lots([lot("just-ended", sale_at=over + 60), lot("long-ended", sale_at=over - 1),
                     lot("future", sale_at=NOW + DAY)], now=NOW - DAY)
    assert store.cleanup_lots(now=NOW) == 3 and shown(store) == ["future", "listed"]
    left = [row[0] for row in store.db.execute("SELECT lot_id FROM auctions ORDER BY lot_id")]
    assert left == ["future", "just-ended", "listed"]
    assert store.cleanup_lots(now=NOW + GONE_AFTER) == 2 and store.cleanup_lots(now=NOW + GONE_AFTER) == 0


def test_time_of_a_sale_is_in_seconds(store):
    assert sale_time((NOW + 60) * 1000) == NOW + 60
    assert [sale_time(v) for v in (None, -5, 0, True, float("nan"), float("inf"), "123")] == [0] * 7
    store.keep_lots([lot("ms", sale_at=(NOW + 60) * 1000)], now=NOW)
    assert store.active_lots(["ferrari"], now=NOW)[0]["sale_at"] == NOW + 60


def test_missing_fields_get_default_values(store):
    for lot_id, data in (("7", json.dumps({"title": "Ferrari 488"})), ("8", "not json")):
        store.db.execute("INSERT INTO auctions VALUES ('copart', ?, 'ferrari', ?, 0, ?, ?)", (lot_id, data, NOW, NOW))
    items = {i["lot_id"]: i for i in store.active_lots(["ferrari"], now=NOW)}
    assert (items["7"]["title"], items["7"]["currency"], items["7"]["bid"]) == ("Ferrari 488", "USD", None)
    assert items["8"]["source"] == "copart" and set(items["8"]) == set(Lot.__dataclass_fields__)


def test_clean_lot_keeps_only_safe_values():
    raw = Lot(source="other", lot_id=" 42 ", brand_slug="ferrari", title="", make="Ferrari", model="Roma",
              year=2021.0, km=float("nan"), bid=-1, buy_now=True, sale_at=(NOW + 60) * 1000,
              location="  Los   Angeles ", photo="javascript:alert(1)", url="https://example.test/lot/42", currency="")
    clean = clean_lot(raw, "copart")
    assert (clean.source, clean.lot_id, clean.title) == ("copart", "42", "2021 Ferrari Roma")
    assert (clean.year, clean.km, clean.bid, clean.buy_now) == (2021, None, None, None)
    assert (clean.sale_at, clean.location, clean.currency) == (NOW + 60, "Los Angeles", "USD")
    assert clean.photo == "" and clean.url == "https://example.test/lot/42"
    assert clean_lot(lot(" "), "copart") is None and clean_lot({"lot_id": "1"}, "copart") is None


# ---------- the loop ----------

class FakeAuction(AuctionSource):
    key, name, interval = "copart", "Copart", 900.0

    def __init__(self, *answers):
        super().__init__()
        self.answers, self.asked = list(answers), []

    async def poll(self, brands):
        self.asked.append(brands)
        answer = self.answers.pop(0) if self.answers else []
        if isinstance(answer, BaseException):
            raise answer
        return answer


@pytest.mark.asyncio
async def test_lots_go_to_the_database_and_not_to_telegram(runner, choose):
    choose(b={"ferrari": "*", "porsche": "*"}, auc={}, paused=True)  # the pause is about listings
    source = FakeAuction([lot("1", sale_at=NOW + 3600, source="whatever"), lot("2", brand="porsche"),
                          lot("3", sale_at=NOW - 60), lot("4", brand="bugatti"), lot("1", sale_at=NOW + 7200), "junk"])
    await runner.watch_auction(source, once=True)
    await source.close()
    assert source.asked == [["ferrari", "porsche"]]
    assert shown(runner.store, "ferrari", "porsche", "bugatti") == ["1", "2"]
    assert runner.store.active_lots(["ferrari"], now=NOW)[0]["source"] == "copart"
    assert runner.tg.sent == runner.tg.notices == [] and not runner.found.path.exists()


@pytest.mark.asyncio
async def test_auction_filter_decides_what_to_ask_for(runner, choose):
    choose(b={"ferrari": "*"}, auc={"b": {"bugatti": "*"}, "src": ["iaai"]})
    assert runner.auction_brands("copart") == [] and runner.auction_brands("iaai") == ["bugatti"]
    source = FakeAuction()
    await runner.watch_auction(source, once=True)
    assert source.asked == [] and source.http is None


@pytest.mark.asyncio
async def test_failing_auction_is_asked_less_often_and_reported_once(runner, clock, monkeypatch, caplog):
    pauses, rests = [], []

    async def nap(seconds):
        pauses.append(seconds)

    async def rest(source, seconds, asked):
        rests.append((seconds, asked))
        raise asyncio.CancelledError

    monkeypatch.setattr("carbot.main.asyncio.sleep", nap)
    monkeypatch.setattr(runner, "rest", rest)
    source = FakeAuction(*[RuntimeError("HTTP 503")] * 3, TimeoutError(), [lot("9")])
    with pytest.raises(asyncio.CancelledError):
        await runner.watch_auction(source)
    await source.close()
    assert pauses == pytest.approx([1800, 3600, 3600, 3600], abs=1)
    assert rests == [(pytest.approx(900, abs=1), ["ferrari", "bugatti"])]
    down, back = runner.tg.notices
    assert "Copart не отвечает" in down and "Copart снова" in back
    assert "Copart: no lots: HTTP 503, next try in 30 min" in caplog.text and shown(runner.store) == ["9"]
    assert runner.user.auction_down == {}


@pytest.mark.asyncio
async def test_brand_switched_on_during_the_pause_is_asked_for_at_once(runner, choose, monkeypatch):
    now = [0.0]

    async def nap(seconds):
        now[0] += seconds
        if now[0] == 30:
            choose(b={"ferrari": "*", "porsche": "*"}, auc={})

    monkeypatch.setattr("carbot.main.asyncio.sleep", nap)
    monkeypatch.setattr("carbot.main.time.monotonic", lambda: now[0])
    choose(b={"ferrari": "*"}, auc={})
    source = FakeAuction(RuntimeError("HTTP 503"))
    await runner.rest(source, 100, ["ferrari"])
    await source.close()
    assert source.asked == [["porsche"]] and now[0] == 100  # one try, a failure waits for the next pass


@pytest.mark.asyncio
async def test_wrong_answer_or_a_pass_that_hangs_does_not_break_the_loop(runner, monkeypatch, caplog):
    class Hanging(FakeAuction):
        async def poll(self, brands):
            await asyncio.Event().wait()

    monkeypatch.setattr("carbot.main.AUCTION_TIMEOUT", 0.01)
    for source in (Hanging(), FakeAuction({"lots": []})):
        await runner.watch_auction(source, once=True)
        await source.close()
    assert caplog.text.count("Copart: no lots") == 2 and shown(runner.store) == []


@pytest.mark.asyncio
async def test_old_lots_are_deleted_every_hour(runner, clock):
    runner.store.keep_lots([lot("removed")], now=NOW - GONE_AFTER - 1)
    runner.store.keep_lots([lot("ok")], now=NOW)
    clock.limit = 2
    with pytest.raises(asyncio.CancelledError):
        await runner.keep_auctions_clean()
    assert clock.naps == [3600, 3600]
    assert [row[0] for row in runner.store.db.execute("SELECT lot_id FROM auctions")] == ["ok"]


def test_auctions_setting(monkeypatch, caplog):
    module = types.ModuleType("fake_auction")
    module.Good = type("Good", (AuctionSource,), {"key": "good", "name": "Good Auctions"})
    monkeypatch.setitem(sys.modules, "fake_auction", module)
    monkeypatch.setattr(main, "AUCTION_SOURCES", {"good": ("fake_auction", "Good"), "broken": ("no_such_module", "X")})
    assert parse_auctions(None) == parse_auctions(" ALL ") == ["good", "broken"]
    assert parse_auctions("off") == [] and parse_auctions("good, good,") == ["good"]
    with pytest.raises(ValueError, match="AUCTIONS: use good, broken"):
        parse_auctions("good, nope")
    made = make_auctions(["good", "broken"], {"good": "http://proxy.test:1"})
    assert list(made) == ["good"] and made["good"].proxy == "http://proxy.test:1" and "broken" in caplog.text
    monkeypatch.setitem(AUCTION_SOURCES, "good", ("fake_auction", "Good"))
    assert [source_name(k) for k in ("copart", "iaai", "good", "nope")] == ["Copart", "IAAI", "Good Auctions", "nope"]


# ---------- the list for the app ----------

@pytest.fixture
def api(tmp_path, store, catalog):
    user = User(store, catalog)
    user.save(json.dumps({"b": {"ferrari": "*", "porsche": {"only": ["911"]}}, "auc": {}}))
    store.keep_lots([lot("later", sale_at=NOW + DAY), lot("soon", sale_at=NOW + 600), lot("undated"),
                     lot("ended", sale_at=NOW - PAST), lot("b", brand="bugatti", sale_at=NOW + 60),
                     lot("p", brand="porsche", source="iaai", model="911", sale_at=NOW + 3600)], now=NOW - 60)
    return WebApi(user, tmp_path, clock=lambda: NOW)


async def get(api, target):
    reply = await api.handle("GET", target, OWN)
    assert reply.status == 200
    return json.loads(reply.body)


@pytest.mark.asyncio
async def test_list_has_active_lots_of_chosen_brands(api):
    data = await get(api, "/api/auctions")
    assert [(i["lot_id"], i["sourceName"]) for i in data["items"]] == [
        ("soon", "Copart"), ("p", "IAAI"), ("later", "Copart"), ("undated", "Copart")]
    assert data["count"] == 4 == (await get(api, "/api/me"))["auctions"]
    assert set(data["items"][0]) == {*Lot.__dataclass_fields__, "sourceName"}
    assert data["sources"] == [{"key": key, "name": source_name(key), "failed": False, "next": 0}
                               for key in AUCTION_SOURCES]


@pytest.mark.asyncio
async def test_app_knows_that_an_auction_does_not_answer(api, runner):
    runner.user = api.user
    await runner.watch_auction(FakeAuction(RuntimeError("HTTP 503")), once=True)
    copart, iaai = (await get(api, "/api/auctions"))["sources"][:2]
    assert copart["failed"] and copart["next"] == pytest.approx(NOW + 1800, abs=1) and not iaai["failed"]
    await runner.watch_auction(FakeAuction(), once=True)
    assert not (await get(api, "/api/auctions"))["sources"][0]["failed"]


@pytest.mark.parametrize("enabled, lots", [(["copart"], ["soon", "later", "undated"]), (["iaai"], ["p"]), ([], [])])
@pytest.mark.asyncio
async def test_auctions_switched_off_in_env_are_not_in_the_app(tmp_path, api, store, catalog, enabled, lots):
    before = api.user.prefs().auc.sources
    api = WebApi(User(store, catalog, auctions=enabled), tmp_path, clock=lambda: NOW)
    data = await get(api, "/api/auctions")
    assert [i["lot_id"] for i in data["items"]] == lots and [x["key"] for x in data["sources"]] == enabled
    assert [x["key"] for x in (await get(api, "/catalog.json"))["auctions"]] == enabled
    me = await get(api, "/api/me")
    assert me["prefs"]["auc"]["src"] == enabled and me["auctions"] == len(lots)
    # after saving the switched off ones are still in the filter, for the day they are back in .env
    api.user.save_auctions(me["prefs"]["auc"])
    assert api.user.prefs().auc.sources == before
    if enabled:
        api.user.save_auctions({**me["prefs"]["auc"], "src": []})
        assert api.user.prefs().auc.sources == before - set(enabled)


@pytest.mark.asyncio
async def test_long_list_is_cut_but_the_number_is_real(api, monkeypatch):
    monkeypatch.setattr("carbot.webapi.AUCTIONS_MAX", 2)
    data = await get(api, "/api/auctions")
    assert [i["lot_id"] for i in data["items"]] == ["soon", "p"] and data["count"] == 4


@pytest.mark.asyncio
async def test_settings_open_even_if_lots_cannot_be_counted(api, monkeypatch):
    monkeypatch.setattr(api.user.store, "count_lots", lambda *a, **k: 1 / 0)
    assert (await get(api, "/api/me"))["auctions"] == 0
