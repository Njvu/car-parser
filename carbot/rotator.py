"""Switches the proxy when dubizzle shows a check instead of listings. Works only if proxies are set in .env.

- PROXY with several addresses separated by commas: the next one is taken in turn. "direct" means no proxy.
- PROXY_ROTATE_URL: the link that changes the IP of a mobile proxy, the provider gives it. If requests already go
  through the proxy, the link is opened and the address stays the same. If the link fails, the next address is taken.

Proxy addresses and the link contain passwords and keys, so they never get into the log or into error texts.
"""
import asyncio
import logging
import time
from urllib.parse import urlsplit

import httpx

log = logging.getLogger(__name__)

DIRECT = {"direct", "none", "-"}
SCHEMES = {"http", "https", "socks5", "socks4"}
SETTLE_SEC = 5
LINK_TIMEOUT = 60
BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/140.0.0.0 Safari/537.36")


class LinkRefused(Exception):
    """The provider refused to change the IP. The text does not contain the key of the link."""


def parse_proxies(raw: str | None) -> list[str | None]:
    out: list[str | None] = []
    for n, part in enumerate((raw or "").split(","), 1):
        entry = part.strip()
        if not entry:
            continue
        proxy = None if entry.lower() in DIRECT else entry
        if proxy:
            u = urlsplit(proxy)
            try:
                port = u.port
            except ValueError:
                port = None
            if u.scheme.lower() not in SCHEMES or not u.hostname or not port:
                raise ValueError(f"PROXY: cannot read address {n}, it should look like http://login:password@host:port")
            if u.scheme.lower().startswith("socks") and u.username:
                raise ValueError(f"PROXY: address {n} is SOCKS with a password, the browser does not support it. "
                                 "Use an HTTP proxy")
        if proxy not in out:
            out.append(proxy)
    return out or [None]


def where(proxy: str | None) -> str:
    if not proxy:
        return "directly"
    u = urlsplit(proxy)
    return f"proxy {u.hostname}:{u.port}"


async def _open_link(url: str, transport=None) -> int:
    # Some providers want the User-Agent of a browser and may answer with {"status": "ok"} or an error in JSON.
    async with httpx.AsyncClient(timeout=LINK_TIMEOUT, follow_redirects=True, transport=transport,
                                 headers={"User-Agent": BROWSER_UA}) as http:
        r = await http.get(url)
    if 200 <= r.status_code < 300:
        try:
            data = r.json()
        except ValueError:
            data = None
        if isinstance(data, dict) and str(data.get("status", "ok")).lower() != "ok":
            raise LinkRefused(f"the provider answered status={str(data.get('status'))[:20]} "
                              f"code={str(data.get('code'))[:10]}")
    return r.status_code


class Rotator:
    def __init__(self, proxies: list[str | None], link: str | None = None, gap: float = 120.0,
                 open_link=_open_link, clock=time.monotonic):
        self.proxies = proxies or [None]
        self.link, self.gap = link or None, gap
        self._open_link, self._clock = open_link, clock
        self.index = 0
        self.tried_at: float | None = None
        self.changes = 0

    @property
    def enabled(self) -> bool:
        return len(self.proxies) > 1 or bool(self.link and any(self.proxies))

    @property
    def current(self) -> str | None:
        return self.proxies[self.index]

    def wait_left(self) -> float:
        if self.tried_at is None:
            return 0.0
        return max(0.0, self.gap - (self._clock() - self.tried_at))

    async def _renew(self) -> None:
        try:
            status = await self._open_link(self.link)
        except LinkRefused as e:
            raise RuntimeError(f"link for a new IP: {e}") from None
        except Exception as e:
            raise RuntimeError(f"link for a new IP did not open ({type(e).__name__})") from None
        if not 200 <= status < 300:
            raise RuntimeError(f"link for a new IP answered with code {status}")

    async def change(self, renew: bool = True) -> str:
        """Changes the IP and returns how requests go now.
        renew=False skips the link and takes the next address, for when the current one does not answer."""
        self.tried_at = self._clock()
        if renew and self.link and self.current is not None:
            try:
                await self._renew()
            except RuntimeError as e:
                if len(self.proxies) < 2:
                    raise
                log.warning("%s, taking the next address", e)
            else:
                self.changes += 1
                await asyncio.sleep(SETTLE_SEC)
                return where(self.current) + ", new IP by the link"
        if len(self.proxies) < 2:
            raise RuntimeError("there is no other address")
        self.index = (self.index + 1) % len(self.proxies)
        self.changes += 1
        return where(self.current)
