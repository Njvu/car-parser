"""The common feed of dubizzle: one request for all brands instead of a page per brand."""
import asyncio

import pytest

import carbot.main as main
from carbot.browser import Blocked, list_url
from carbot.main import BRAND_PAGE_EVERY, FRESH_SESSION_AFTER, IDLE_PAUSE, STALE_AFTER
from carbot.rotator import Rotator
from helpers import NOW, FakeSite, hit, page


@pytest.fixture
def ready(runner):
    """The first pass over the pages of brands is done."""
    runner.site.pages = {"ferrari": page([hit(1)]), "bugatti": page([hit(2, "bugatti", "chiron")])}
    asyncio.run(runner.cycle())
    assert runner.tg.sent == [] and runner.store.has_brand("ferrari") and runner.store.has_brand("bugatti")
    runner.site.calls.clear()
    return runner


def test_feed_address_has_no_brand():
    assert list_url("") == "https://uae.dubizzle.com/motors/used-cars/?sorting=date_desc"


@pytest.mark.asyncio
async def test_feed_reports_new_cars_of_chosen_brands_once(ready):
    ready.site.feed = page([hit(3), hit(4, "lamborghini"), hit(5, "bugatti", "divo"), hit(1),
                            hit(6, "bugatti", created=NOW - 9 ** 9)])
    for _ in range(2):
        assert await ready.feed_cycle() == 1
    assert ready.tg.ids == [3, 5] and ready.site.calls == []
    assert [c.id for c in ready.latest["ferrari"]] == [3, 1]


@pytest.mark.asyncio
async def test_latest_cars_stay_when_the_brand_is_not_in_the_feed(ready):
    ready.site.feed = page([hit(3)])
    await ready.feed_cycle()
    assert [c.id for c in ready.latest["bugatti"]] == [2]


@pytest.mark.asyncio
async def test_brand_switched_on_later_is_first_read_from_its_own_page(ready, choose):
    choose(b={"ferrari": "*", "porsche": "*"})
    ready.site.pages["porsche"] = page([hit(10 + i, "porsche", "911") for i in range(3)])
    ready.site.feed = page([hit(12, "porsche", "911")])
    await ready.feed_cycle()
    assert ready.site.calls == ["porsche"] and ready.tg.sent == [] and not ready.need_page
    ready.site.feed = page([hit(20, "porsche", "911"), hit(12, "porsche", "911")])
    await ready.feed_cycle()
    assert ready.tg.ids == [20]


@pytest.mark.asyncio
async def test_page_of_a_new_brand_is_asked_again_after_a_refusal(ready, choose):
    choose(b={"porsche": "*"})
    await ready.feed_cycle()
    assert ready.need_page == {"porsche"} and not ready.store.has_brand("porsche")
    ready.site.pages["porsche"] = page([hit(10, "porsche", "911")])
    await ready.feed_cycle()
    assert not ready.need_page and ready.store.has_brand("porsche")
    choose(b={"ferrari": "*"})
    ready.need_page = {"porsche"}  # switched off again before its page was read
    await ready.feed_cycle()
    assert not ready.need_page and ready.site.calls == ["porsche", "porsche"]


@pytest.mark.asyncio
async def test_after_a_long_break_old_news_is_not_sent(ready, clock):
    clock.now += STALE_AFTER + 1
    fresh = clock.now - 60
    ready.site.feed = page([hit(3, created=fresh)])
    ready.site.pages = {"ferrari": page([hit(3, created=fresh)]), "bugatti": page([hit(2, "bugatti")])}
    for _ in range(2):  # one brand page per pass
        await ready.feed_cycle()
    assert ready.site.calls == ["ferrari", "bugatti"] and ready.tg.sent == [] and ready.store.price(3)[0]


@pytest.mark.asyncio
async def test_session_of_the_browser_is_renewed_in_time(ready):
    ready.site.requests = FRESH_SESSION_AFTER
    await ready.feed_cycle()
    assert ready.site.restarts == [True] and ready.site.requests == 1


@pytest.mark.asyncio
async def test_refused_feed_is_a_failed_pass(ready):
    ready.site.feed_error = Blocked("feed: no data", captcha=True)
    assert await ready.feed_cycle() == 0 and ready.blocks == 1 and ready.site.restarts == []
    ready.site.feed_error = RuntimeError("strange page")
    assert await ready.feed_cycle() == 0
    ready.site.feed_error = Blocked("feed: no data")
    await ready.feed_cycle()
    assert await ready.feed_cycle() == 0 and ready.site.restarts == [False] and ready.blocks == 0


@pytest.mark.asyncio
async def test_pages_of_brands_are_visited_in_turn(ready):
    for _ in range(BRAND_PAGE_EVERY * 2):
        await ready.feed_cycle()
    assert ready.site.calls == ["ferrari", "bugatti"]


@pytest.mark.asyncio
async def test_browser_is_closed_while_dubizzle_is_switched_off(runner, choose, clock):
    choose(b={"ferrari": "*"}, sites=["encar"])
    clock.limit = 2
    with pytest.raises(asyncio.CancelledError):
        await runner.watch_dubizzle()
    assert runner.site.closed == 1 and runner.site.requests == 0

    choose(b={"ferrari": "*"}, sites=["dubizzle"])
    runner.site.pages["ferrari"] = page([hit(1)])
    clock.limit = 5  # two of them make the pause of 20 seconds after the pages
    with pytest.raises(asyncio.CancelledError):
        await runner.watch_dubizzle()
    assert runner.site.starts == 1 and runner.site.calls == ["ferrari"]  # the page first, then the feed
    assert runner.site.requests == 2


@pytest.mark.asyncio
async def test_window_is_closed_soon_after_dubizzle_is_switched_off(runner, choose, clock, monkeypatch):
    """The site refuses and the pause is long, but the switch in the app works at once."""
    choose(b={"ferrari": "*"})
    clock.limit = 5
    nap = main.asyncio.sleep

    async def switch_off(seconds):
        choose(b={"ferrari": "*"}, sites=["encar"])
        await nap(seconds)

    monkeypatch.setattr("carbot.main.asyncio.sleep", switch_off)
    with pytest.raises(asyncio.CancelledError):
        await runner.watch_dubizzle()
    assert runner.site.closed == 1 and clock.naps == [IDLE_PAUSE] * 5 and runner.down_cycles == 1


@pytest.mark.asyncio
async def test_browser_that_does_not_start_is_tried_again(runner, choose, clock, caplog):
    choose(b={"ferrari": "*"})
    runner.site.running = False
    tries = []

    async def start(fresh=False):
        tries.append(fresh)
        if len(tries) < 3:
            raise RuntimeError("BrowserType.launch: Executable doesn't exist at C:/x\nLooks like...")
        runner.site.running = True

    runner.site.start = start
    await runner.start_site(once=False)
    assert len(tries) == 3 and clock.naps == [15, 15, 15] and "run install.bat or install.sh" in caplog.text
    tries.clear()
    await runner.start_site(once=True)
    assert len(tries) == 1


class ProxySite(FakeSite):
    """Opens only through some of the proxies, others show a check or do not connect at all."""

    def __init__(self, clock, dead=(), captcha=()):
        super().__init__()
        self.clock, self.dead, self.captcha_on, self.tried, self.read_at = clock, dead, set(captcha), [], None
        self.running = False

    async def start(self, fresh=False):
        self.tried.append(self.proxy)
        self.running = self.proxy not in self.dead
        if not self.running:
            raise RuntimeError("net::ERR_PROXY_CONNECTION_FAILED")

    async def restart(self, fresh=False):
        await self.start(fresh)

    async def feed_data(self):
        if not self.running:
            raise Blocked("feed: the browser is not running")
        return await super().feed_data()

    async def brand_data(self, brand, page_no=1):
        data = await super().brand_data(brand, page_no)
        self.read_at = self.read_at or sum(self.clock.naps)
        return data


@pytest.fixture
def through(runner, choose, clock, monkeypatch):
    """Watches dubizzle through these proxies until the pauses are used up."""
    async def go(proxies, limit, **kw):
        choose(b={"ferrari": "*", "bugatti": "*"})
        runner.site = ProxySite(clock, **kw)
        runner.site.pages = {"ferrari": page([hit(1)]), "bugatti": page([hit(2, "bugatti")])}
        runner.rotator = Rotator(proxies, gap=120, clock=lambda: sum(clock.naps))
        runner.site.proxy, clock.limit = runner.rotator.current, limit
        with pytest.raises(asyncio.CancelledError):
            await runner.watch_dubizzle()
        return runner.site

    return go


@pytest.mark.asyncio
async def test_dead_proxies_are_skipped_while_working(through, runner):
    site = await through(["a", "b", "c"], 40, dead=["b"], captcha=["a"])
    assert site.proxy == "c" and site.read_at <= 300  # one pause of four minutes


@pytest.mark.asyncio
async def test_dead_proxies_are_skipped_at_the_start(through, runner):
    site = await through(["a", "b"], 5, dead=["a"])
    assert site.tried == ["a", "b"] and site.read_at < 60


@pytest.mark.asyncio
async def test_browser_that_does_not_come_back_is_opened_with_growing_pauses(runner, choose, clock):
    choose(b={"ferrari": "*"})
    site = runner.site = ProxySite(clock)
    site.pages["ferrari"] = page([hit(1)])
    pauses, next_pause = [], runner.next_pause

    async def remember(passed, elapsed):
        site.dead, site.running = [None], False  # after the first pass the site cannot be opened any more
        pauses.append(round(await next_pause(passed, 0)))
        if len(pauses) == 8:
            raise asyncio.CancelledError
        return pauses[-1]

    runner.next_pause = remember
    with pytest.raises(asyncio.CancelledError):
        await runner.watch_dubizzle()
    assert pauses == [20, 240, 480, 960, 1800, 1800, 1800, 1800]
    assert len(site.tried) == 8  # one try in every pass
    assert len(runner.tg.notices) == 1 and "dubizzle не отвечает" in runner.tg.notices[0]
