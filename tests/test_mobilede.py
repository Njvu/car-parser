"""mobile.de through Bright Data: the page, the order of brands, the request counter, the exchange with MCP."""
import asyncio
import json
import re
from dataclasses import replace
from datetime import date, datetime, timezone

import httpx
import pytest

from carbot.main import Runner, Settings
from carbot.sources import SourceError
from carbot.sources import mobilede as md
from carbot.store import Store
from carbot.telegram import caption
from helpers import FakeSite, FakeTelegram

# Data of the search page in pieces: the list, the cards and a row with the time of posting linked as "$L9"
FLIGHT = "\n".join([
    '5:["$","div",null,{"listings":[' + ",".join([
        json.dumps({"id": 111, "type": "regular", "attr": {"cn": "DE", "loc": "München", "fr": "05/2024", "ml": "5.600 km"},
                    "contact": {"enumType": "DEALER"}, "price": {"grs": {"amount": 259850.4}},
                    "make": {"localized": "Ferrari"}, "model": {"localized": "296 GTB"}}),
        json.dumps({"id": 222, "type": "topInCategory", "attr": {"cn": "NL", "loc": "Utrecht", "ml": "50 km"},
                    "contact": {"enumType": "FSBO"}, "price": {"grs": {"amount": 98770}},
                    "make": {"localized": "Rolls-Royce"}, "model": {"localized": "Andere"}}),
        json.dumps({"id": 333, "type": "regular", "attr": {}, "price": {"grs": {"amount": 9000}},
                    "make": {"localized": "Opel"}, "model": {"localized": "Corsa"}}),
    ]) + ']}]',
    '6:["$","div",null,{"listingId":111,"listingType":"regular","children":[["$","$Lf4",null,{"src":'
    '"img.classistatic.de/api/v1/mo-prod/images/aa/photo1","testId":"base-result-listing-1-image"}],'
    '["$","$Lf7",null,{"isSponsored":false,"shortTitle":"Ferrari 296 GTB","subTitle":"Racing \\"seats\\"",'
    '"title":"Ferrari 296 GTB Racing \\"seats\\""}],["$","div",null,{"data-testid":"online-since",'
    '"children":["$L12f","6.12.2026, 12:42"]}],["$","$L12b",null,{"name":"Example","src":'
    '"img.classistatic.de/api/v1/mo-prod/images/bb/logo"}]]}]',
    '7:["$","div",null,{"listingId":222,"listingType":"topInCategory","children":[["$","$Lf7",null,'
    '{"shortTitle":"Rolls-Royce Andere","subTitle":"20/25 DHC","title":"Rolls-Royce 20/25 DHC"}],"$L9"]}]',
    '9:["$","div",null,{"data-testid":"online-since","children":["$L12f","4.7.2026, 18:27"]}]',
    'f4:I[1234,[],"Image"]',
])


def page_html(flight=FLIGHT, parts=3):
    size = len(flight) // parts + 1
    chunks = [flight[i:i + size] for i in range(0, len(flight), size)]
    scripts = "".join(f"<script>self.__next_f.push([1,{json.dumps(c)}])</script>" for c in chunks)
    return f"<html><head></head><body><div>cards</div>{scripts}</body></html>"


def utc(*args):
    return int(datetime(*args, tzinfo=timezone.utc).timestamp())


def test_parse_page_fields():
    cars = md.parse_page(page_html())
    assert [c.id for c in cars] == ["111", "222"]  # Opel is not in our list
    a, b = cars
    assert (a.brand_slug, a.make, a.model, a.title, a.specs) == (
        "ferrari", "Ferrari", "296 GTB", 'Ferrari 296 GTB Racing "seats"', 'Racing "seats"')
    assert (a.price, a.currency, a.year, a.km, a.seller, a.seller_type) == (259850, "EUR", 2024, 5600, "dealer", "DL")
    assert (a.location, a.site) == ("München", "mobilede")
    assert a.url == "https://suchen.mobile.de/fahrzeuge/details.html?id=111"
    assert a.photos == ["https://img.classistatic.de/api/v1/mo-prod/images/aa/photo1?rule=mo-1600"]  # the logo of the dealer is not a photo
    assert a.created_at == utc(2026, 12, 6, 11, 42)  # winter time, UTC+1
    assert (b.brand_slug, b.model, b.title, b.seller, b.seller_type) == (
        "rolls-royce", "", "Rolls-Royce 20/25 DHC", "private", "OW")  # "Andere" is not a model
    assert (b.location, b.year, b.km, b.photos) == ("Utrecht, NL", None, 50, [])
    assert b.created_at == utc(2026, 7, 4, 16, 27)  # summer time, UTC+2


def test_parse_page_errors():
    with pytest.raises(SourceError):
        md.parse_page("<html>Access denied</html>")
    with pytest.raises(SourceError):
        md.parse_page(page_html('1:["$","div",null,{"children":[]}]'))


def test_berlin_dst_edges():
    assert md.berlin(datetime(2026, 3, 29, 1, 59)) == utc(2026, 3, 29, 0, 59)
    assert md.berlin(datetime(2026, 3, 29, 3, 0)) == utc(2026, 3, 29, 1, 0)
    assert md.berlin(datetime(2026, 10, 25, 2, 59)) == utc(2026, 10, 25, 0, 59)
    assert md.berlin(datetime(2026, 10, 25, 3, 0)) == utc(2026, 10, 25, 2, 0)
    assert md.berlin(datetime(2026, 12, 31, 23, 0)) == utc(2026, 12, 31, 22, 0)


def test_rare_brands_share_a_request_and_common_ones_get_their_own():
    main, flood, _ = md.plan(["ferrari", "mercedes-benz", "rolls-royce", "bmw", "porsche", "bugatti", "ferrari",
                              "no-such-brand"])
    assert [lane.brands for lane in main] == [("ferrari", "rolls-royce", "bugatti")]
    assert [lane.brands for lane in flood] == [("mercedes-benz",), ("bmw",), ("porsche",)]
    assert md.plan([])[:2] == ([], [])
    many = md.plan([b for b in md.MOBILEDE if b not in md.HEAVY])[0]
    assert len(many) == 2 and len(many[0].tokens) == md.LANE_MAX
    url = md.search_url(main[0])
    assert url.startswith("https://suchen.mobile.de/fahrzeuge/search.html?")
    assert "ms=8600%3B%3B%3B&ms=21600%3B%3B%3B" in url and "sb=doc&od=down" in url and "&p=" not in url


def test_parse_page_keeps_photos_and_dates_to_their_own_card():
    stranger = ('8:["$","div",null,{"listingId":222,"children":[["$","$Lf4",null,{"src":"img.classistatic.de/x/'
                'foreign","testId":"top-result-listing-2-image"}],"1.1.2020, 10:00"]}]')
    flight = FLIGHT.replace('"$L12b",null,{"name":"Example"', '"$L8",null,{"name":"Example"') + "\n" + stranger
    a = md.parse_page(page_html(flight))[0]
    assert a.id == "111" and a.photos == ["https://img.classistatic.de/api/v1/mo-prod/images/aa/photo1?rule=mo-1600"]
    assert a.created_at == utc(2026, 12, 6, 11, 42)


def test_parse_page_empty_result_new_cars_and_duplicates():
    assert md.parse_page(page_html('3:["$","div",null,{"searchResults":{"numResultsTotal":0,"listings":[]}}]')) == []
    item = {"id": 444, "type": "regular", "isConditionNew": True, "attr": {"loc": "Wien", "cn": "AT"},
            "price": {"grs": {"amount": 100}}, "make": {"localized": "Porsche"}, "model": {"localized": "911"}}
    flight = ('5:["$","div",null,{"listings":[' + json.dumps(item) + "," + json.dumps(item) + ']}]\n'
              '6:["$","div",null,{"listingId":444,"children":[{"subTitle":"-","title":"Porsche 911"}]}]')
    info = {}
    cars = md.parse_page(page_html(flight), info)
    assert [c.id for c in cars] == ["444"]  # the same id twice
    car = cars[0]
    assert car.year == datetime.now(timezone.utc).year  # a new car without a registration date
    assert (car.specs, car.location, car.photos) == ("", "Wien, AT", [])
    assert info == {"oldest": 0, "regular": 0}


class FakeStore:
    def __init__(self):
        self.meta = {}
        self.fail = ""

    def get_meta(self, key):
        if self.fail == "read":
            raise OSError("disk")
        return self.meta.get(key)

    def set_meta(self, key, value):
        if self.fail == "write":
            raise OSError("database is locked")
        self.meta[key] = value


def test_budget_window_limit_and_persistence():
    store = FakeStore()
    budget = md.Budget(3, store)
    day = utc(2026, 12, 6, 10, 0)
    for i in range(3):
        budget.spend(day + i, turn=i + 1)
    assert budget.used(date(2026, 12, 6)) == 3 and budget.left(date(2026, 12, 6)) == 0
    assert (budget.last(), budget.turn()) == (day + 2, 3)
    assert list(store.meta) == [md.Budget.KEY]
    with pytest.raises(md.BudgetSpent):
        budget.spend(day + 10)
    again = md.Budget(3, store)  # after a restart
    assert again.used(date(2027, 1, 5)) == 3  # the last day of the window
    assert again.used(date(2027, 1, 6)) == 0
    again.spend(utc(2027, 1, 6, 9, 0))
    assert again.used(date(2027, 1, 6)) == 1


@pytest.mark.parametrize("fail", ["read", "write", "broken"])
def test_budget_fails_closed(fail):
    store = FakeStore()
    if fail == "broken":
        store.meta[md.Budget.KEY] = "{broken"
    else:
        store.fail = fail
    with pytest.raises(SourceError, match="request counter"):
        md.Budget(5, store).spend()


def test_interval_limits_and_staleness(monkeypatch):
    monkeypatch.delenv("MOBILEDE_EVERY_MIN", raising=False)
    source = md.MobileDe(key="k")
    assert source.interval == 600
    assert source.budget.limit == 4464 and source.budget.limit * 600 <= md.WINDOW_DAYS * 86400
    assert source.stale_after == md.STALE_MIN
    source.period = 20
    assert source.stale_after == 3 * 20 * 600  # a brand that is asked rarely
    monkeypatch.setenv("MOBILEDE_EVERY_MIN", "1")
    fast = md.MobileDe(key="k")
    assert fast.interval == md.MIN_EVERY == 547  # more often would break the limit
    assert fast.budget.limit <= md.MAX_LIMIT == 4900
    monkeypatch.setenv("MOBILEDE_EVERY_MIN", "abc")
    assert md.every() == 600


def test_unwrap():
    body = {"url": "u", "content": "<html>", "next": {"snapshot_id": "s1", "start": 40000}}
    text = "SECURITY NOTICE ...\n=====UNTRUSTED_ab12_BEGIN=====\n" + json.dumps(body) + "\n=====UNTRUSTED_ab12_END====="
    assert md.unwrap(text) == body
    with pytest.raises(SourceError, match="Account not active"):
        md.unwrap("Account not active: The Bright Data account is not active.")


def mcp_transport(log, chunks, stuck=False, status=None):
    """MCP server: initialize gives a session, web_fetch gives parts of the page with a link to the next one."""
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        log.append((request, body))
        if body["method"] == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {}},
                                  headers={"mcp-session-id": "sess-1"})
        if body["method"] == "notifications/initialized":
            return httpx.Response(202)
        if status:
            return httpx.Response(status)
        args = body["params"]["arguments"]
        index = 0 if "snapshot_id" not in args else int(args["start"]) // 10
        data = {"url": args["url"], "content": chunks[index]}
        if index + 1 < len(chunks):
            data["next"] = {"snapshot_id": "snap", "start": 0 if stuck else (index + 1) * 10}
        text = "=====UNTRUSTED_ff_BEGIN=====" + json.dumps(data) + "=====UNTRUSTED_ff_END====="
        event = "event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": body["id"],
                                                        "result": {"content": [{"type": "text", "text": text}]}})
        return httpx.Response(200, text=event, headers={"content-type": "text/event-stream"})
    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_page_reads_all_chunks_and_counts_one_request():
    log = []
    source = md.MobileDe(key="secret-token")
    source.http = httpx.AsyncClient(transport=mcp_transport(log, ["aaa", "bbb", "ccc"]),
                                    headers=source.client().headers)
    html = await source.page("https://suchen.mobile.de/x")
    assert html == "aaabbbccc"
    assert source.budget.used() == 1  # the rest of the page is not counted
    calls = [b for _, b in log if b["method"] == "tools/call"]
    assert len(calls) == 3 and calls[1]["params"]["arguments"]["snapshot_id"] == "snap"
    for request, _ in log:
        assert request.headers["authorization"] == "Bearer secret-token"
        assert "secret-token" not in str(request.url)
    assert log[-1][0].headers["mcp-session-id"] == "sess-1"
    await source.close()


@pytest.mark.asyncio
async def test_page_stops_when_reading_does_not_advance_and_resets_session():
    log = []
    source = md.MobileDe(key="k")
    source.http = httpx.AsyncClient(transport=mcp_transport(log, ["a", "b", "c"], stuck=True))
    with pytest.raises(SourceError, match="does not advance"):
        await source.page("u")
    assert len([b for _, b in log if b["method"] == "tools/call"]) == 1 and source.budget.used() == 1
    source.http = httpx.AsyncClient(transport=mcp_transport([], ["a"], status=500))
    source.budget = md.Budget(10)
    with pytest.raises(SourceError, match="HTTP 500"):
        await source.page("u")
    assert source.session is None  # the next request opens a new session
    await source.close()


@pytest.mark.asyncio
async def test_page_sends_nothing_when_counter_is_unavailable():
    log = []
    store = FakeStore()
    store.fail = "write"
    source = md.MobileDe(key="k")
    source.bind(store)
    source.http = httpx.AsyncClient(transport=mcp_transport(log, ["x"]))
    with pytest.raises(SourceError, match="request counter"):
        await source.page("u")
    assert log == []
    await source.close()


@pytest.mark.asyncio
async def test_page_waits_for_pace_and_stops_at_limit(monkeypatch):
    waits = []

    async def fake_sleep(seconds):
        waits.append(seconds)
    monkeypatch.setattr(md.asyncio, "sleep", fake_sleep)
    log = []
    source = md.MobileDe(key="k")
    source.budget.limit = 2
    source.http = httpx.AsyncClient(transport=mcp_transport(log, ["x"]))
    await source.page("u")
    assert waits == []
    await source.page("u")
    assert len(waits) == 1 and waits[0] > source.interval - 5
    sent = len(log)
    with pytest.raises(md.BudgetSpent):
        await source.page("u")
    assert source.budget.used() == 2 and len(log) == sent
    await source.close()


@pytest.mark.asyncio
async def test_page_without_key():
    with pytest.raises(SourceError, match="BRIGHTDATA_API_KEY"):
        await md.MobileDe(key="").page("u")


def test_second_copy_with_the_same_database_stays_quiet(tmp_path):
    store = Store(tmp_path / "cars.db")
    first, second = md.MobileDe(key="k"), md.MobileDe(key="k")
    first.bind(store)
    second.bind(store)
    assert not first.locked_out and second.locked_out
    assert asyncio.run(second.poll(["ferrari"])) == {}
    first.lock.handle.close()
    store.close()


@pytest.mark.asyncio
async def test_poll_rotates_lanes_and_handles_errors(monkeypatch):
    source = md.MobileDe(key="k")
    asked = []

    async def fake_page(url, turn=None):
        asked.append(url)
        source.budget.spend(turn=turn)
        return page_html()
    monkeypatch.setattr(source, "page", fake_page)
    brands = ["ferrari", "rolls-royce", "mercedes-benz"]
    first = await source.poll(brands)
    assert set(first) == {"ferrari", "rolls-royce"}
    assert [c.id for c in first["ferrari"]] == ["111"] and [c.id for c in first["rolls-royce"]] == ["222"]
    second = await source.poll(brands)
    assert set(second) == {"ferrari", "rolls-royce"}  # two of three requests are common
    third = await source.poll(brands)
    assert third == {"mercedes-benz": []}  # every third one is for a whole common brand
    assert "ms=8600" in asked[0] and "ms=17200%3B%3B%3B" in asked[2] and "8600" not in asked[2]
    assert source.budget.turn() == 3
    assert await source.poll([]) == {}

    async def spent(url, turn=None):
        raise md.BudgetSpent("limit")
    monkeypatch.setattr(source, "page", spent)
    assert await source.poll(brands) == {}  # the limit is not a failure of the site

    async def broken(url, turn=None):
        raise SourceError("Bright Data: HTTP 500")
    monkeypatch.setattr(source, "page", broken)
    result = await source.poll(brands)
    assert set(result) == {"ferrari", "rolls-royce"}  # the turn is not lost
    assert all(isinstance(v, SourceError) for v in result.values())


class FakeCatalog:
    """A few models of Mercedes and Porsche."""
    rates = {"EUR": 4.0}

    def model_slug(self, brand, name):
        name = name.lower().replace("-", " ")
        for slug, key in (("g-class", "g class"), ("s-class", "s class"), ("911", "911"), ("cayenne", "cayenne")):
            if name.startswith(key) or name == key:
                return slug
        if brand == "mercedes-benz" and re.match(r"g \d", name):
            return "g-class"
        return ""


def test_model_tokens_use_groups_and_fall_back_to_whole_brand():
    cat = FakeCatalog()
    assert md.model_tokens("mercedes-benz", {"g-class"}, cat) == ("17200;;12;",)  # the whole G-Klasse group
    assert md.model_tokens("porsche", {"911", "cayenne"}, cat) == ("20100;;40;", "20100;18;;")
    assert md.model_tokens("mercedes-benz", {"g-class", "no-such"}, cat) is None  # unknown model: the whole brand
    assert md.model_tokens("ferrari", {"roma"}, cat) is None  # no table of models for this brand
    assert md.model_tokens("mercedes-benz", set(), cat) is None


def test_plan_puts_narrowed_heavy_brands_into_the_common_request():
    cat = FakeCatalog()
    main, flood, sig = md.plan(["ferrari", "mercedes-benz", "porsche"], {"mercedes-benz": {"g-class"}, "porsche": None}, cat)
    assert [x.brands for x in main] == [("ferrari", "mercedes-benz")] and [x.brands for x in flood] == [("porsche",)]
    url = md.search_url(main[0], 25000)
    assert "ms=8600%3B%3B%3B&ms=17200%3B%3B12%3B&p=25000%3A" in url
    assert sig == {"ferrari": "8600;;;", "mercedes-benz": "17200;;12;", "porsche": "*"}
    assert [md.pick(main, flood, turn).brands for turn in range(6)] == [
        ("ferrari", "mercedes-benz"), ("ferrari", "mercedes-benz"), ("porsche",)] * 2


@pytest.mark.asyncio
async def test_poll_sends_price_floor_and_requeries_silently_when_filters_change(monkeypatch):
    source = md.MobileDe(key="k")
    asked = []

    async def fake_page(url, turn=None):
        asked.append(url)
        source.budget.spend(turn=turn)
        return page_html()
    monkeypatch.setattr(source, "page", fake_page)
    cat = FakeCatalog()
    source.tune({"models": {"mercedes-benz": {"g-class"}}, "price_min": 400_000}, cat)
    await source.poll(["ferrari", "mercedes-benz"])
    assert "ms=17200%3B%3B12%3B" in asked[0] and "p=97000%3A" in asked[0]  # 400000 AED / 4 * 0.97
    assert source.requery == set()
    await source.poll(["ferrari", "mercedes-benz"])
    assert source.requery == set()
    source.tune({"models": {"mercedes-benz": None}, "price_min": None}, cat)
    await source.poll(["ferrari", "mercedes-benz"])
    assert "ms=17200%3B%3B%3B" in asked[2] and "p=" not in asked[2]
    assert source.requery == {"mercedes-benz"}  # a wider request: this pass is silent
    await source.poll(["ferrari", "mercedes-benz"])
    assert source.requery == {"ferrari"}  # no lowest price any more
    again = md.MobileDe(key="k")
    again.budget = source.budget  # after a restart
    again.tune({"models": {}, "price_min": None}, cat)
    monkeypatch.setattr(again, "page", fake_page)
    await again.poll(["ferrari"])
    assert again.requery == set()


# ---------- in the program ----------

@pytest.fixture
def german(tmp_path, clock, store, catalog):
    settings = Settings(token="t", chats=["42"], brands=["ferrari", "bugatti"], sites=["dubizzle", "mobilede"])
    runner = Runner(settings, data=tmp_path, store=store, site=FakeSite(), tg=FakeTelegram(), catalog=catalog,
                    sources={"mobilede": md.MobileDe(key="k")}, auctions={})
    yield runner
    lock = runner.sources["mobilede"].lock
    if lock and lock.handle:
        lock.handle.close()


def test_counter_is_kept_in_the_database_of_the_program(german):
    source = german.sources["mobilede"]
    assert source.budget.store is german.store and not source.locked_out
    source.budget.spend()
    assert md.Budget(4800, german.store).used() == 1


@pytest.mark.asyncio
async def test_no_requests_until_germany_is_switched_on(german, monkeypatch):
    source, asked = german.sources["mobilede"], []

    async def fake_page(url, turn=None):
        asked.append(url)
        source.budget.spend(turn=turn)
        return page_html()

    monkeypatch.setattr(source, "page", fake_page)
    await german.watch(source, once=True)
    assert asked == []
    german.user.save(json.dumps({"b": {"ferrari": "*"}, "sites": ["mobilede"], "pmin": 400_000}))
    await german.watch(source, once=True)
    assert len(asked) == 1 and "ms=8600" in asked[0] and "&p=" in asked[0]
    assert [c.id for c in german.latest["mobilede:ferrari"]] == ["111"] and german.tg.sent == []
    german.user.save(json.dumps({"b": {"ferrari": "*"}, "sites": ["mobilede"], "paused": True}))
    await german.watch(source, once=True)
    assert len(asked) == 1


def test_caption_names_the_country_of_the_dealer():
    a, b = md.parse_page(page_html())
    assert "📍 Германия, München" in caption(a, "new") and "📍 Germany, München" in caption(a, "new", lang="en")
    assert "📍 Нидерланды, Utrecht" in caption(b, "new") and "📍 Netherlands, Utrecht" in caption(b, "new", lang="en")
    assert "📍 XK, Pristina" in caption(replace(b, location="Pristina, XK"), "new")
    assert "📍 Германия" in caption(replace(b, location=""), "new")
    # on other sites the code after the comma is not a country
    assert "📍 Канада, Toronto, ON" in caption(replace(b, site="autotrader", location="Toronto, ON"), "new")
