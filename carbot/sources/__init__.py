"""Listing sites other than dubizzle. Each one is a Source that returns fresh listings of the asked brands, newest
first. dubizzle works through a real browser and lives in carbot/browser.py."""
import asyncio
import re

import httpx

from carbot.parser import Car

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/142.0.0.0 Safari/537.36")
TIMEOUT = 20


class SourceError(Exception):
    """The site did not return listings (an error, a block, an answer we cannot read)."""


class Source:
    key = ""
    interval = 30.0  # seconds between passes over all brands
    parallel = 2  # how many brands to ask for at the same time
    # Raise this number when a request starts to return more than before (page size, number of pages, filters).
    # The next pass is then silent again, otherwise everything "seen for the first time" would come at once.
    scope = 1
    # True if requests cost money: no polling while notifications are paused
    paid = False

    def __init__(self, proxy: str | None = None):
        self.proxy = proxy
        self.http: httpx.AsyncClient | None = None

    def bind(self, store) -> None:
        """Gives the database to sources that have to remember something between restarts."""

    async def ready(self) -> None:
        """Waits for the next allowed request. Only sources with a request limit need it."""

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=TIMEOUT, proxy=self.proxy or None, follow_redirects=True,
                                 headers={"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"})

    async def start(self) -> None:
        if self.http is None:
            self.http = self.client()

    async def close(self) -> None:
        http, self.http = self.http, None
        if http:
            await http.aclose()

    async def enrich(self, car: Car) -> Car:
        """Reads the page of a listing (time of posting and so on). Called only for listings not seen before."""
        return car

    async def latest(self, brand: str) -> list[Car]:
        """First page of the brand, newest first."""
        raise NotImplementedError

    async def poll(self, brands: list[str]) -> dict[str, list[Car] | Exception]:
        """Fresh listings of every brand. A brand that failed gets an exception instead of a list."""
        await self.start()
        gate = asyncio.Semaphore(max(1, self.parallel))

        async def one(brand: str):
            async with gate:
                try:
                    return await self.latest(brand)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    return e

        results = await asyncio.gather(*(one(b) for b in brands))
        return dict(zip(brands, results))


def describe(err: BaseException) -> str:
    """First line of an error for the log, without passwords of proxies."""
    text = str(err).splitlines()[0] if str(err) else type(err).__name__
    return re.sub(r"://[^/@\s]+@", "://***@", text)[:300]
