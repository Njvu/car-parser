"""dubizzle page by page: the first silent pass, new cars, price drops, messages, blocks and proxies."""
import asyncio
import json
from dataclasses import replace

import pytest

from carbot.browser import Blocked, list_url
from carbot.catalog import Catalog
from carbot.main import DROP, NEW, Runner, seed_key
from carbot.rotator import Rotator
from helpers import NOW, FakeSite, FakeTelegram, hit, page, rows

PROXY = "http://u:p@a.test:8000"
LINK = "https://changeip.test/?proxy_key=secret123"


def events(runner):
    return [(row["url"].rstrip("/").rsplit("/", 1)[-1], row["event"]) for row in rows(runner.found.path)]


# ---------- what is reported ----------

@pytest.mark.asyncio
async def test_first_pass_is_silent_then_new_cars_are_reported(runner):
    runner.site.pages["ferrari"] = page([hit(1), hit(2)], [("roma", "Roma"), ("f80", "F80")])
    assert await runner.check_brand("ferrari") == 0
    assert runner.tg.sent == [] and not runner.found.path.exists() and runner.store.price(1) == (True, 1_000_000)
    # the page of a brand also has the list of its models
    assert list(runner.catalog.brands["ferrari"].models)[:2] == ["roma", "f80"]
    saved = json.loads(runner.catalog.path.read_text(encoding="utf-8"))
    assert saved["brands"][0]["models"][1] == {"slug": "f80", "name": "F80"}

    runner.site.pages["ferrari"] = page([hit(3), hit(1), hit(2)])
    assert await runner.check_brand("ferrari") == 1
    assert runner.tg.ids == [3] and "Новое объявление" in runner.tg.sent[0][2]
    assert events(runner) == [("3", NEW)]
    assert await runner.check_brand("ferrari") == 0 and runner.tg.ids == [3]


@pytest.mark.asyncio
async def test_everything_works_without_telegram(runner):
    runner.user.tg = None
    runner.site.pages["ferrari"] = page([hit(1)])
    await runner.check_brand("ferrari")
    runner.site.pages["ferrari"] = page([hit(2), hit(1, price=900_000)])
    assert await runner.check_brand("ferrari") == 2
    assert events(runner) == [("1", DROP), ("2", NEW)] and runner.store.next_message() is None
    row = rows(runner.found.path)[0]
    assert (row["brand"], row["model"], row["price"], row["currency"]) == ("Ferrari", "Roma", "900000", "AED")
    await runner.notify("dubizzle_down")  # nobody to write to, and that is fine


@pytest.mark.asyncio
async def test_send_existing_reports_the_first_pass_too(runner):
    runner.s.send_existing = True
    runner.site.pages["ferrari"] = page([hit(1), hit(2, created=NOW - 1000 * 3600)])
    assert await runner.check_brand("ferrari") == 2 and runner.tg.ids == [2, 1]


@pytest.mark.asyncio
async def test_filters_and_currency_come_from_the_app(runner, choose):
    runner.site.pages["ferrari"] = page([hit(1)])
    await runner.check_brand("ferrari")
    choose(b={"ferrari": {"only": ["f40"]}}, cur="USD", lang="en")
    runner.site.pages["ferrari"] = page([hit(2, model="roma"), hit(3, model="f40"), hit(1)])
    assert await runner.check_brand("ferrari") == 1
    assert runner.tg.ids == [3] and "$" in runner.tg.sent[0][2] and "New listing" in runner.tg.sent[0][2]
    # a car that did not match is remembered, it does not come later
    choose(b={"ferrari": "*"})
    assert await runner.check_brand("ferrari") == 0 and runner.store.price(2)[0]


@pytest.mark.asyncio
async def test_nothing_is_reported_on_pause(runner, choose):
    runner.site.pages["ferrari"] = page([hit(1)])
    await runner.check_brand("ferrari")
    choose(b={"ferrari": "*"}, paused=True)
    runner.site.pages["ferrari"] = page([hit(2), hit(1)])
    assert await runner.check_brand("ferrari") == 0 and runner.tg.sent == [] and not runner.found.path.exists()


@pytest.mark.asyncio
async def test_message_waits_for_telegram_and_the_car_is_written_once(runner, tmp_path):
    runner.site.pages["ferrari"] = page([hit(1)])
    await runner.check_brand("ferrari")
    runner.tg.dead = {"42"}
    runner.site.pages["ferrari"] = page([hit(3), hit(2), hit(1)])
    assert await runner.check_brand("ferrari") == 2 and await runner.check_brand("ferrari") == 0
    assert runner.tg.ids == [] and runner.store.price(2)[0] and events(runner) == [("2", NEW), ("3", NEW)]

    again = Runner(runner.s, data=tmp_path, store=runner.store, site=FakeSite(), tg=FakeTelegram(), sources={},
                   catalog=runner.catalog, auctions={})  # the program was restarted
    await again.post(once=True)
    assert again.tg.ids == [2, 3] and "ferrari 2" in again.tg.sent[0][2] and again.store.next_message() is None


@pytest.mark.asyncio
async def test_pauses_grow_while_telegram_does_not_answer(runner, clock, car, caplog):
    runner.store.put_message(car, "text")
    runner.tg.dead = {"42"}
    clock.limit = 7
    with pytest.raises(asyncio.CancelledError):
        await runner.post()
    assert clock.naps == [60, 120, 240, 480, 960, 1800, 1800] and "next try in 1 min" in caplog.text

    async def broken(*args):
        raise RuntimeError("no network")

    runner.tg.send, clock.limit = broken, 8
    with pytest.raises(asyncio.CancelledError):
        await runner.post()
    assert "Telegram: no network" in caplog.text and runner.store.next_message()[1] == car


@pytest.mark.asyncio
async def test_message_that_telegram_will_never_take_does_not_stop_the_others(runner, car):
    runner.store.put_message(car, "bad")
    runner.store.put_message(replace(car, id=5), "good")
    runner.tg.dead, runner.tg.rejected = {"42"}, True
    await runner.post(once=True)
    assert runner.store.next_message() is None


@pytest.mark.asyncio
async def test_new_message_wakes_the_sender_up(runner, car):
    job = asyncio.create_task(runner.post())
    await asyncio.wait({job}, timeout=0.05)
    assert not job.done() and runner.tg.sent == []
    await runner.deliver(car, "ferrari", NEW, None)
    for _ in range(100):  # up to 5 s on a slow computer, asyncio.sleep is replaced in the tests
        await asyncio.wait({job}, timeout=0.05)
        if runner.tg.ids:
            break
    assert runner.tg.ids == [car.id]
    job.cancel()


@pytest.mark.asyncio
async def test_half_of_an_emoji_in_a_title_does_no_harm(runner):
    cut = hit(1)
    cut["name"] = {"en": "Ferrari \ud83d"}
    runner.site.pages["ferrari"] = page([cut])
    assert await runner.check_brand("ferrari") == 0 and runner.store.has_brand("ferrari")
    cut["price"] = 900_000
    assert await runner.check_brand("ferrari") == 1
    assert rows(runner.found.path)[0]["title"] == "Ferrari ?" and "Ferrari ?" in runner.tg.sent[0][2]


@pytest.mark.asyncio
async def test_bumped_old_listing_is_not_new_and_price_drops_follow_the_switch(runner, choose):
    old = NOW - 100 * 3600
    runner.site.pages["ferrari"] = page([hit(1)])
    await runner.check_brand("ferrari")
    runner.site.pages["ferrari"] = page([hit(2, created=old), hit(1)])
    assert await runner.check_brand("ferrari") == 0 and runner.store.price(2)[0]

    runner.site.pages["ferrari"] = page([hit(2, price=900_000, created=old), hit(1, price=1_100_000)])
    assert await runner.check_brand("ferrari") == 1
    assert "Цена снижена" in runner.tg.sent[0][2] and events(runner) == [("2", DROP)]
    assert runner.store.price(1)[1] == 1_100_000 and runner.store.price(2)[1] == 900_000

    choose(b={"ferrari": "*"}, drops=False)
    runner.site.pages["ferrari"] = page([hit(2, price=800_000, created=old)])
    assert await runner.check_brand("ferrari") == 0 and runner.store.price(2)[1] == 800_000


@pytest.mark.asyncio
async def test_dry_run_prints_instead_of_sending(runner, capsys):
    runner.dry, runner.user.tg = True, None
    runner.site.pages["ferrari"] = page([hit(1)])
    await runner.check_brand("ferrari")
    runner.site.pages["ferrari"] = page([hit(2), hit(1)])
    assert await runner.check_brand("ferrari") == 1
    printed = capsys.readouterr().out
    assert "ferrari 2" in printed and "https://dubai.dubizzle.com/" in printed and "<b>" not in printed
    assert not runner.found.path.exists()


# ---------- cities ----------

def test_addresses_and_keys_of_cities():
    assert list_url("ferrari") == "https://uae.dubizzle.com/motors/used-cars/ferrari/?sorting=date_desc"
    assert list_url("ferrari", 2, "abudhabi") == \
        "https://abudhabi.dubizzle.com/motors/used-cars/ferrari/?sorting=date_desc&page=2"
    assert seed_key("ferrari", "dubai") == seed_key("ferrari", "") == "ferrari"
    assert seed_key("ferrari", "abudhabi") == "ferrari@abudhabi"
    assert seed_key("bmw", "", "encar") == "bmw#encar" and seed_key("bmw", "", "encar", 2) == "bmw#encar~2"


@pytest.mark.parametrize("cities, host", [(["abudhabi"], "abudhabi"), (["dubai", "abudhabi"], "uae")])
def test_one_city_opens_the_site_of_that_city(tmp_path, runner, cities, host):
    one = Runner(replace(runner.s, cities=cities), data=tmp_path, store=runner.store, catalog=runner.catalog,
                 sources={}, auctions={})
    assert one.site.host == host


@pytest.mark.asyncio
async def test_new_city_is_silent_at_first_and_other_emirates_go_with_dubai(runner):
    runner.site.pages["ferrari"] = page([hit(1)])
    await runner.check_brand("ferrari")
    assert runner.store.has_brand("ferrari") and runner.store.has_brand("ferrari@abudhabi")

    runner.store.db.execute("DELETE FROM brands WHERE brand = 'ferrari@abudhabi'")
    runner.site.pages["ferrari"] = page([hit(5, city="sharjah"), hit(4, city="abudhabi"), hit(2), hit(1)])
    assert await runner.check_brand("ferrari") == 2 and runner.tg.ids == [2, 5]
    assert runner.store.price(4)[0] and [c.id for c in runner.latest["ferrari"]] == [5, 4, 2, 1]

    runner.site.pages["ferrari"] = page([hit(7, city="ajman"), hit(6, city="abudhabi"), hit(4, city="abudhabi")])
    assert await runner.check_brand("ferrari") == 2 and runner.tg.ids == [2, 5, 6, 7]


@pytest.mark.asyncio
async def test_dubai_cars_come_even_if_dubai_is_not_in_the_list_of_cities(runner):
    runner.s.cities = ["abudhabi", "sharjah"]
    runner.site.pages["ferrari"] = page([hit(1)])
    await runner.check_brand("ferrari")
    runner.site.pages["ferrari"] = page([hit(3, city="ajman"), hit(2), hit(1)])
    assert await runner.check_brand("ferrari") == 2 and runner.tg.ids == [2, 3]


@pytest.mark.asyncio
async def test_city_chosen_in_the_app(runner, choose):
    runner.site.pages["ferrari"] = page([hit(1)])
    await runner.check_brand("ferrari")
    choose(b={"ferrari": "*"}, city="abudhabi")
    runner.site.pages["ferrari"] = page([hit(3, city="abudhabi"), hit(2), hit(1)])
    assert await runner.check_brand("ferrari") == 1 and runner.tg.ids == [3]


# ---------- the site refuses ----------

def track(runner, *brands):
    """These brands are switched on in the app."""
    runner.catalog = Catalog(runner.catalog.path.with_name("other.json"), list(brands))
    runner.user.catalog, runner.user.saved = runner.catalog, None


@pytest.mark.asyncio
async def test_browser_restarts_after_several_refusals_and_a_failed_restart_is_survived(runner):
    track(runner, "ferrari", "bugatti", "rolls-royce", "koenigsegg")
    assert await runner.cycle() == 0
    assert runner.site.restarts == [False] and runner.blocks == 1

    runner.site.restart_error = RuntimeError("net::ERR_INTERNET_DISCONNECTED\nstack")
    await runner.cycle()
    assert len(runner.site.restarts) == 2 and not runner.site.running

    # the browser is back after the first brand of the next pass, the other brands are read normally
    runner.site.restart_error = None
    runner.site.pages["bugatti"] = page([hit(1, "bugatti")])
    assert await runner.cycle() == 1 and runner.site.running and runner.store.has_brand("bugatti")


@pytest.mark.asyncio
async def test_pauses_grow_while_the_site_refuses_and_telegram_hears_about_it_once(runner):
    pauses = [await runner.next_pause(await runner.cycle(), 5.0) for _ in range(8)]
    assert pauses[0] == 240 and pauses == sorted(pauses) and pauses[-1] == 1800
    assert len(runner.tg.notices) == 1 and "dubizzle не отвечает" in runner.tg.notices[0]

    runner.site.pages["ferrari"] = page([hit(1)])
    runner.site.running = True
    assert await runner.next_pause(await runner.cycle(), 5.0) == 15  # the common feed is next, minus the time spent
    assert runner.down_cycles == 0 and len(runner.tg.notices) == 2 and "снова работает" in runner.tg.notices[1]
    await runner.next_pause(1, 0)
    assert len(runner.tg.notices) == 2


@pytest.mark.asyncio
async def test_one_failed_pass_is_not_worth_a_message(runner):
    await runner.next_pause(await runner.cycle(), 5.0)
    runner.site.pages["ferrari"] = page([hit(1)])
    await runner.next_pause(await runner.cycle(), 5.0)
    assert runner.tg.notices == []


def rotate(runner, proxies, link=None, status=200):
    """Puts test proxies into the runner. Returns opened links and a clock that can be moved."""
    opened, clock = [], [1000.0]

    async def open_link(url):
        opened.append(url)
        if status == 200:
            runner.site.captcha_on = set()
        return status

    runner.rotator = Rotator(proxies, link, 120, open_link=open_link, clock=lambda: clock[0])
    runner.site.proxy = runner.rotator.current
    return opened, clock


@pytest.mark.asyncio
async def test_check_on_the_site_switches_to_the_next_proxy(runner):
    track(runner, "ferrari")
    _, clock = rotate(runner, [None, PROXY])
    runner.site.captcha_on = {None}
    runner.site.pages["ferrari"] = page([hit(1)])
    assert await runner.cycle() == 1
    assert runner.site.proxy == PROXY and runner.site.restarts == [True] and runner.blocks == 0

    runner.site.captcha_on = {PROXY}  # too early for another change
    assert await runner.cycle() == 0 and runner.site.proxy == PROXY and runner.rotator.changes == 1
    clock[0] += 121
    assert await runner.cycle() == 1 and runner.site.proxy is None and runner.site.restarts == [True, True]


@pytest.mark.asyncio
async def test_mobile_proxy_gets_a_new_ip_by_the_link(runner):
    track(runner, "ferrari")
    opened, _ = rotate(runner, [PROXY], LINK)
    runner.site.captcha_on = {PROXY}
    runner.site.pages["ferrari"] = page([hit(1)])
    assert await runner.cycle() == 1
    assert opened == [LINK] and runner.site.proxy == PROXY and runner.site.restarts == [True]


@pytest.mark.asyncio
async def test_without_other_addresses_the_program_just_waits(runner, caplog):
    track(runner, "ferrari")
    runner.site.captcha_on = {None}
    assert await runner.cycle() == 0 and runner.site.restarts == [] and runner.blocks == 1

    rotate(runner, [PROXY], LINK, status=503)
    runner.site.captcha_on = {PROXY}
    assert await runner.cycle() == 0 and runner.site.restarts == [] and runner.rotator.changes == 0
    assert "503" in caplog.text and "secret123" not in caplog.text and "u:p@" not in caplog.text


@pytest.mark.asyncio
async def test_dead_proxy_is_left_without_opening_the_link(runner):
    track(runner, "ferrari", "bugatti", "rolls-royce", "koenigsegg")

    class DeadProxy(FakeSite):
        async def brand_data(self, brand, page_no=1):
            if self.proxy == PROXY:
                raise Blocked(f"{brand}: net::ERR_TUNNEL_CONNECTION_FAILED")
            return await super().brand_data(brand, page_no)

    runner.site = DeadProxy()
    opened, _ = rotate(runner, [None, PROXY], LINK)
    runner.rotator.index, runner.site.proxy = 1, PROXY
    runner.site.pages["koenigsegg"] = page([hit(1, "koenigsegg")])
    assert await runner.cycle() == 1
    assert runner.site.proxy is None and opened == [] and runner.store.has_brand("koenigsegg")
