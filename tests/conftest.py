import asyncio

import pytest

from carbot.auctions import AUCTION_SOURCES
from carbot.catalog import Catalog
from carbot.main import Runner, Settings
from carbot.parser import Car
from carbot.store import Store
from helpers import NOW, FakeSite, FakeTelegram, dumps


@pytest.fixture(autouse=True)
def russian_computer(monkeypatch):
    """The language of this computer must not change the results."""
    monkeypatch.setattr("carbot.user.system_lang", lambda: "ru")


@pytest.fixture
def car():
    return Car(
        id=123, title="Ferrari SF90", make="Ferrari", model="SF90 Stradale",
        price=1000000, year=2023, km=10200, specs="GCC Specs",
        seller="owner", location="Dubai, Al Quoz, Area",
        url="https://example.test/car/123", photos=[], created_at=1_700_000_000,
    )


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "cars.db")
    yield s
    s.close()


@pytest.fixture
def catalog(tmp_path):
    """Two brands that are on at the first start and two that can be added in the app."""
    cat = Catalog(tmp_path / "catalog.json", ["ferrari", "bugatti"], extra=["porsche", "lamborghini"],
                  sites=["dubizzle", "encar", "mobilede"])
    cat.learn("ferrari", "Ferrari", [("roma", "Roma"), ("sf90-stradale", "SF90 Stradale"), ("f40", "F40")])
    cat.learn("bugatti", "Bugatti", [("chiron", "Chiron"), ("divo", "Divo")])
    cat.learn("porsche", "Porsche", [("911", "911"), ("cayenne", "Cayenne"), ("taycan", "Taycan"),
                                     ("panamera", "Panamera"), ("cayman", "Cayman")])
    cat.learn("lamborghini", "Lamborghini", [("huracan", "Huracan"), ("aventador", "Aventador")])
    return cat


@pytest.fixture
def clock(monkeypatch):
    """Time for carbot.main, and no real pauses there. clock.now can be moved, clock.naps has the pauses."""
    class Clock:
        now, naps, limit = NOW, [], 0

    c = Clock()
    c.naps = []

    async def nap(seconds):
        c.naps.append(seconds)
        if c.limit and len(c.naps) >= c.limit:
            raise asyncio.CancelledError

    monkeypatch.setattr("carbot.main.asyncio.sleep", nap)
    monkeypatch.setattr("carbot.main.time.time", lambda: c.now)
    monkeypatch.setattr("carbot.main.random.uniform", lambda low, high: (low + high) / 2)
    return c


class PromptRunner(Runner):
    """Messages go to Telegram right after every car, so tests do not need the task that sends them."""

    async def offer(self, *args):
        found = await super().offer(*args)
        if self.tg:
            await self.post(once=True)
        return found


@pytest.fixture
def runner(tmp_path, clock, store, catalog):
    s = Settings(token="t", chats=["42"], brands=["ferrari", "bugatti"], sites=["dubizzle", "encar"],
                 auctions=list(AUCTION_SOURCES))
    return PromptRunner(s, data=tmp_path, store=store, site=FakeSite(), tg=FakeTelegram(), catalog=catalog, sources={},
                        auctions={})


@pytest.fixture
def choose(runner):
    """Saves settings the way the app does it."""
    return lambda **prefs: runner.user.save(dumps(prefs))
