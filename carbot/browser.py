"""dubizzle through a real browser (Playwright): the site serves its pages only to browsers."""
import asyncio
import logging
import sys
from contextlib import suppress
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import async_playwright

from carbot.parser import NoData, page_data

log = logging.getLogger(__name__)

ALL_CITIES_HOST = "uae"
PAGE_TIMEOUT = 45000
FETCH_TIMEOUT = 30
BROWSER_ARGS = ["--disable-blink-features=AutomationControlled", "--webrtc-ip-handling-policy=disable_non_proxied_udp"]
SYSTEMS = {"win32": "Windows NT 10.0; Win64; x64", "darwin": "Macintosh; Intel Mac OS X 10_15_7"}
IMPERVA_MARKS = ("_incapsula_resource", "incapsula incident", "request unsuccessful")


class Blocked(Exception):
    """The site did not return listings. captcha is True if it asked for a check."""

    def __init__(self, message: str, captcha: bool = False):
        super().__init__(message)
        self.captcha = captcha


def looks_like_captcha(html: str, frame_urls=()) -> bool:
    """The page of Imperva (a check or a refusal) instead of listings."""
    low = (html or "").lower()
    if "__next_data__" in low:
        return False
    urls = [u.lower() for u in frame_urls]
    return any(m in low for m in IMPERVA_MARKS) or any("_incapsula_resource" in u or "captcha" in u for u in urls)


def base_url(host: str = ALL_CITIES_HOST) -> str:
    return f"https://{host}.dubizzle.com"


def list_url(slug: str, page: int = 1, host: str = ALL_CITIES_HOST) -> str:
    """Listings of a brand, newest first. An empty slug is the common feed of all brands."""
    url = f"{base_url(host)}/motors/used-cars/{slug + '/' if slug else ''}?sorting=date_desc"
    return url + (f"&page={page}" if page > 1 else "")


def _proxy(url: str | None) -> dict | None:
    if not url:
        return None
    u = urlsplit(url)
    d = {"server": f"{u.scheme}://{u.hostname}:{u.port}"}
    if u.username:
        d.update(username=unquote(u.username), password=unquote(u.password or ""))
    return d


def _user_agent(version: str) -> str:
    system = SYSTEMS.get(sys.platform, "X11; Linux x86_64")
    return (f"Mozilla/5.0 ({system}) AppleWebKit/537.36 (KHTML, like Gecko) "
            f"Chrome/{version.split('.')[0]}.0.0.0 Safari/537.36")


class Dubizzle:
    def __init__(self, profile: Path, headless: bool = False, proxy: str | None = None,
                 host: str = ALL_CITIES_HOST):
        """host is the subdomain: uae for the whole country, dubai or abudhabi for one city."""
        self.profile, self.headless, self.proxy, self.host = profile, headless, proxy, host
        self._pw = self._ctx = self._page = None
        self._wipe = False
        self.requests = 0  # requests in this browser session

    async def start(self, fresh: bool = False):
        self._wipe = self._wipe or fresh
        try:
            self._pw = await async_playwright().start()
            ua = None
            if self.headless:
                probe = await self._pw.chromium.launch(headless=True)
                ua = _user_agent(probe.version)
                await probe.close()
            proxy = _proxy(self.proxy)
            self._ctx = await self._pw.chromium.launch_persistent_context(
                str(self.profile), channel="chromium", headless=self.headless, proxy=proxy, user_agent=ua,
                args=BROWSER_ARGS + ([] if proxy else ["--no-proxy-server"]),
                ignore_default_args=["--enable-automation"],
                locale="en-US", timezone_id="Asia/Dubai", viewport={"width": 1366, "height": 900})
            if self._wipe:
                await self._ctx.clear_cookies()
                self._wipe = False
            self._page = self._ctx.pages[0] if self._ctx.pages else await self._ctx.new_page()
            self.requests = 0
            await self._open(f"{base_url(self.host)}/motors/used-cars/")
        except BaseException:
            await self.close()
            raise

    @property
    def running(self) -> bool:
        return self._page is not None

    async def close(self):
        ctx, pw = self._ctx, self._pw
        self._ctx = self._pw = self._page = None
        if ctx:
            with suppress(Exception):
                await ctx.close()
        if pw:
            with suppress(Exception):
                await pw.stop()

    async def restart(self, fresh: bool = False):
        await self.close()
        await self.start(fresh)

    async def _open(self, url: str) -> str:
        await self._page.goto(url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT)
        html = ""
        for _ in range(15):
            with suppress(PlaywrightError):
                await self._page.wait_for_load_state("domcontentloaded", timeout=10000)
                html = await self._page.content()
                if "__NEXT_DATA__" in html:
                    return html
            await asyncio.sleep(2)
        return html

    async def _fetch(self, url: str) -> str:
        return await asyncio.wait_for(self._page.evaluate("""async (url) => {
            const r = await fetch(url, {credentials: 'include', headers: {'accept': 'text/html'}});
            return await r.text();
        }""", url), FETCH_TIMEOUT)

    async def feed_data(self) -> dict:
        """The common feed of all brands, newest first."""
        return await self.brand_data("")

    async def brand_data(self, slug: str, page: int = 1) -> dict:
        label = slug or "feed"
        if not self.running:
            raise Blocked(f"{label}: the browser is not running")
        url = list_url(slug, page, self.host)
        self.requests += 1
        fetched = ""
        try:
            fetched = await self._fetch(url)
            return page_data(fetched)
        except (NoData, asyncio.TimeoutError) as e:
            if looks_like_captcha(fetched):
                # The site already asks for a check, opening the whole page would not help.
                raise Blocked(f"{label}: {e}", captcha=True) from e
            log.info("%s: the quick request failed (%s), opening the page", label, e)
        except Exception as e:
            log.info("%s: request error (%s), opening the page", label, e)
        html = ""
        try:
            html = await self._open(url)
            return page_data(html)
        except (NoData, PlaywrightError, asyncio.TimeoutError) as e:
            raise Blocked(f"{label}: {str(e).splitlines()[0] if str(e) else type(e).__name__}",
                          captcha=await self._captcha(html)) from e

    async def _captcha(self, html: str) -> bool:
        urls = []
        with suppress(Exception):
            html = html or await self._page.content()
            urls = [f.url for f in self._page.frames]
        return looks_like_captcha(html, urls)
