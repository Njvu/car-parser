"""Sites other than dubizzle: first pass, prices in other currencies, failures, sites with a request limit."""
import asyncio
from dataclasses import replace

import pytest

from carbot.main import STALE_AFTER
from carbot.sources import Source, SourceError, describe
from carbot.sources.registry import MODULES, make_source
from carbot.sites import DUBIZZLE, SITES
from helpers import NOW, rows


class FakeSource(Source):
    """Gives out prepared answers, then empty lists."""
    key, interval = "encar", 100.0

    def __init__(self, *answers):
        super().__init__()
        self.answers, self.asked, self.read, self.tuned = list(answers), [], [], []

    async def poll(self, brands):
        self.asked.append(brands)
        answer = self.answers.pop(0) if self.answers else {b: [] for b in brands}
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def enrich(self, car):
        self.read.append(car.id)
        return replace(car, created_at=car.created_at or NOW - 60)


@pytest.fixture
def korean(car):
    return replace(car, id="kr-1", site="encar", currency="KRW", price=50_000_000, model="Roma", location="Seoul",
                   specs="", seller="dealer", seller_type="DL", created_at=NOW - 100, url="https://encar.test/1")


@pytest.fixture
def on_encar(runner, choose):
    choose(b={"ferrari": "*"}, sites=["dubizzle", "encar"])
    runner.rates.aed["KRW"] = 0.0026
    return runner


def test_every_site_but_dubizzle_has_a_module():
    assert set(MODULES) == set(SITES) - {DUBIZZLE}
    for key in MODULES:
        assert make_source(key).key == key
    with pytest.raises(ValueError):
        make_source("nope")


@pytest.mark.asyncio
async def test_first_pass_is_silent_then_the_car_comes_with_a_price_in_dirhams(on_encar, korean):
    source, r = FakeSource(), on_encar
    assert await r.check_site(source, "ferrari", [korean]) == 0
    assert r.tg.sent == [] and source.read == [] and r.store.has_brand("ferrari#encar")

    new = replace(korean, id="kr-2", model="SF90 Stradale", created_at=0)
    assert await r.check_site(source, "ferrari", [new, korean]) == 1
    assert r.tg.ids == ["kr-2"] and source.read == ["kr-2"]  # only pages of new listings are opened
    text = r.tg.sent[0][2]
    assert "Encar" in text and "50 000 000 ₩" in text and "130 000 AED" in text and "Корея, Seoul" in text
    row, = rows(r.found.path)
    assert (row["site"], row["price"], row["currency"], row["price_aed"]) == ("Encar", "50000000", "KRW", "130000")

    first, second = r.latest["encar:ferrari"]
    assert (first.id, first.model_slug, first.price_aed) == ("kr-2", "sf90-stradale", 130_000)
    assert (second.model_slug, second.brand_slug) == ("roma", "ferrari")


@pytest.mark.asyncio
async def test_price_drop_in_the_currency_of_the_site(on_encar, korean):
    source = FakeSource()
    await on_encar.check_site(source, "ferrari", [korean])
    assert await on_encar.check_site(source, "ferrari", [replace(korean, price=45_000_000)]) == 1
    assert "<s>50 000 000 ₩</s>" in on_encar.tg.sent[0][2] and "45 000 000 ₩" in on_encar.tg.sent[0][2]


@pytest.mark.asyncio
async def test_first_pass_again_after_a_long_break_or_a_wider_request(on_encar, korean, clock):
    source, r = FakeSource(), on_encar
    await r.check_site(source, "ferrari", [korean])
    clock.now += STALE_AFTER + 1
    assert await r.check_site(source, "ferrari", [replace(korean, id="kr-2", created_at=clock.now - 60)]) == 0
    source.scope = 2  # the source asks for more than before
    assert await r.check_site(source, "ferrari", [replace(korean, id="kr-3", created_at=clock.now - 60)]) == 0
    source.requery = {"ferrari"}  # the filters inside the request have changed
    assert await r.check_site(source, "ferrari", [replace(korean, id="kr-4", created_at=clock.now - 60)]) == 0
    source.requery = set()
    assert await r.check_site(source, "ferrari", [replace(korean, id="kr-5", created_at=clock.now - 60)]) == 1
    assert r.tg.ids == ["kr-5"]


@pytest.mark.asyncio
async def test_page_of_a_listing_that_cannot_be_read_is_not_a_problem(on_encar, korean, monkeypatch):
    class Slow(FakeSource):
        async def enrich(self, car):
            await asyncio.Event().wait()

    monkeypatch.setattr("carbot.main.ENRICH_TIMEOUT", 0.01)
    source = Slow()
    await on_encar.check_site(source, "ferrari", [korean])
    assert await on_encar.check_site(source, "ferrari", [replace(korean, id="kr-2")]) == 1


@pytest.mark.asyncio
async def test_one_failed_brand_does_not_stop_the_others(on_encar, choose, korean, caplog):
    caplog.set_level("INFO", logger="carbot")
    choose(b={"ferrari": "*", "bugatti": "*"}, sites=["encar"])
    source = FakeSource({"bugatti": SourceError("HTTP 503"), "ferrari": [korean]})
    await on_encar.watch(source, once=True)
    assert source.asked == [["ferrari", "bugatti"]]
    assert on_encar.store.has_brand("ferrari#encar") and not on_encar.store.has_brand("bugatti#encar")
    assert "Encar, bugatti: no listings: HTTP 503" in caplog.text
    assert "Encar: 1 of 2 brands read, 1 cars on the pages, 0 reported" in caplog.text


@pytest.mark.asyncio
async def test_site_that_is_down_is_asked_less_often_and_reported_once(on_encar, clock):
    clock.limit = 6
    source = FakeSource(*[SourceError("HTTP 503")] * 5)
    with pytest.raises(asyncio.CancelledError):
        await on_encar.watch(source)
    assert clock.naps == pytest.approx([200, 400, 800, 900, 900, 100], abs=1)
    down, back = on_encar.tg.notices
    assert "Encar не отвечает" in down and "Encar снова" in back


@pytest.mark.asyncio
async def test_switched_off_site_gets_no_requests(runner, choose, clock):
    source = FakeSource()
    await runner.watch(source, once=True)  # only dubizzle is on at the first start
    choose(b={}, sites=["encar"])
    await runner.watch(source, once=True)
    assert source.asked == [] and runner.tracked("dubizzle") == []
    choose(b={"lamborghini": "*", "ferrari": "*"}, sites=["encar"])
    assert runner.tracked("encar") == ["ferrari", "lamborghini"]


@pytest.mark.asyncio
async def test_paid_site_is_not_asked_on_pause_and_hears_what_is_wanted(runner, choose, korean):
    source = FakeSource({"ferrari": [korean]}, {"ferrari": [replace(korean, id="kr-2", created_at=NOW - 50)]})
    source.paid = True
    source.tune = lambda wants, catalog: source.tuned.append(wants)
    choose(b={"ferrari": {"only": ["roma"]}, "bugatti": "*"}, sites=["encar"], pmin=100_000, paused=True)
    await runner.watch(source, once=True)
    assert source.asked == []
    choose(b={"ferrari": {"only": ["roma"]}, "bugatti": "*"}, sites=["encar"], pmin=100_000)
    for _ in range(2):
        await runner.watch(source, once=True)
    assert source.tuned[0] == {"models": {"ferrari": {"roma"}, "bugatti": None}, "price_min": 100_000}
    assert [c.id for c in runner.latest["encar:ferrari"]] == ["kr-2", "kr-1"]  # such a site is read in parts


@pytest.mark.asyncio
async def test_empty_answer_of_a_limited_site_is_not_a_failure(runner, choose, clock):
    choose(b={"ferrari": "*"}, sites=["encar"])
    clock.limit = 5
    with pytest.raises(asyncio.CancelledError):
        await runner.watch(FakeSource(*[{}] * 5))
    assert clock.naps == pytest.approx([100] * 5, abs=1) and runner.tg.notices == []


def test_new_model_with_a_clear_name_gets_into_the_catalog_once(runner, korean, caplog):
    caplog.set_level("INFO", logger="carbot")
    urus = replace(korean, make="Lamborghini", model="Urus")
    cars = runner.prepare("encar", "lamborghini", [urus, replace(urus, id="kr-2", model="Urus S")], NOW)
    assert [c.model_slug for c in cars] == ["urus", "urus"] and caplog.text.count("model Urus added") == 1
    models = runner.catalog.brands["lamborghini"].models
    assert list(models.items())[-1] == ("urus", "Urus") and '"urus"' in runner.catalog.path.read_text(encoding="utf-8")

    before = dict(models)
    for junk in ("Unspecified", "other", "296", "우루스", "GT", "", "N/A", "A" * 40, "  ", "Andere"):
        assert runner.model_of("lamborghini", replace(urus, model=junk)) == "", junk
    assert runner.model_of("lamborghini", replace(urus, model="Whatever", model_slug="huracan")) == "huracan"
    assert models == before


def test_time_of_posting_is_the_moment_we_saw_the_car_if_the_site_hides_it(runner, korean):
    unknown = replace(korean, created_at=0)
    assert runner.prepare("encar", "ferrari", [unknown], NOW)[0].created_at == NOW
    runner.store.remember("ferrari", unknown)
    assert runner.prepare("encar", "ferrari", [unknown], NOW)[0].created_at == 0


def test_errors_in_the_log_hide_proxy_passwords():
    text = describe(RuntimeError("ConnectError http://user:hunter2@a.test:80 failed\nsecond line"))
    assert "hunter2" not in text and "a.test" in text and "second" not in text
    assert describe(TimeoutError()) == "TimeoutError"
