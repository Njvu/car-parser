"""Start of the program: reads .env, watches the sites and the auctions, serves the app at http://127.0.0.1:8080."""
import argparse
import asyncio
import logging
import math
import os
import random
import re
import sys
import threading
import time
import webbrowser
from contextlib import suppress
from dataclasses import dataclass, field, fields, replace
from importlib import import_module
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

from carbot.auctions import AUCTION_SOURCES, AuctionSource, Lot
from carbot.brands import DEFAULT_BRANDS, MAKES
from carbot.browser import Blocked, Dubizzle
from carbot.catalog import CITY_NAMES, DEFAULT_CITIES, SEED_FILE, Catalog, city_name
from carbot.found import FoundCsv
from carbot.i18n import t
from carbot.money import Rates, amount
from carbot.parser import SLUG, Car, cars_from, models_from, whole_text
from carbot.prefs import Prefs, auction_filter, matches, uae_area
from carbot.rotator import Rotator, parse_proxies, where
from carbot.sites import DUBIZZLE, MOBILEDE, SITES, latest_key, parse_sites
from carbot.sources import Source, describe
from carbot.sources.registry import make_source
from carbot.store import Store, sale_time
from carbot.telegram import Telegram, TelegramError, caption, plain
from carbot.user import User
from carbot.webapi import WebApi

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
WEBAPP = ROOT / "webapp"
log = logging.getLogger("carbot")

NEW, DROP = "new", "price_drop"  # what can happen to a listing, also the last column of found.csv
IDLE_PAUSE = 15  # seconds, how often to look whether something was switched on in the app
SEND_GAP = 1.5  # seconds between cars in Telegram
SEND_RETRY_MIN = 60  # Telegram does not answer: the pause before the next try, then twice as long every time
SEND_RETRY_MAX = 1800
DOWN_NOTICE_AFTER = 2  # failed passes in a row before a message in Telegram
STALE_AFTER = 6 * 3600  # not checked for longer: remember what is on the site now, do not report it as new
LATEST_KEEP = 25
ENRICH_TIMEOUT = 15
RATES_EVERY = 1800
FOUND_EVERY = 30
SITE_BACKOFF_MAX = 900

# dubizzle
BLOCKS_BEFORE_RESTART = 3
START_RETRY_MIN = 15
START_RETRY_MAX = 300
BACKOFF_MAX = 1800
FRESH_SESSION_AFTER = 30  # requests in one browser session, then a new one begins
BRAND_PAGE_EVERY = 15  # passes of the feed between visits to the page of one brand
HEARTBEAT_EVERY = 30

# auctions
AUCTION_TIMEOUT = 600
AUCTION_BACKOFF_MAX = 3600
AUCTION_MIN_INTERVAL = 10.0
AUCTION_CLEANUP_EVERY = 3600
LOT_TEXT_MAX = 300
LOT_URL_MAX = 2000
LOT_URLS = ("url", "photo")
LOT_NUMBERS = ("year", "km", "bid", "buy_now")

EXTRA_MODEL = re.compile(r"[A-Za-z][A-Za-z0-9 .-]{1,29}")
NOT_MODELS = {"unspecified", "other", "others", "unknown", "n/a", "andere"}


# ---------- settings from .env ----------

def _flag(name: str, default: bool) -> bool:
    value = os.getenv(name, "").strip().lower()
    return value in {"1", "true", "yes", "on"} if value else default


def _number(name: str, default: float, low: float, high: float = float("inf")) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a number, not {raw!r}")
    return min(max(value, low), high)


def _slugs(name: str, default: list[str]) -> list[str]:
    out = []
    for part in os.getenv(name, "").split(","):
        slug = part.strip().lower()
        if not slug:
            continue
        if not SLUG.fullmatch(slug):
            raise ValueError(f"{name}: write a brand as in the dubizzle address (rolls-royce), not {part.strip()!r}")
        if slug not in out:
            out.append(slug)
    return out or list(default)


def _http_proxy(name: str) -> str | None:
    """HTTP proxy from .env. The error does not show the value, there may be a password in it."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        u = urlsplit(raw)
        good = u.scheme.lower() in ("http", "https") and u.hostname and u.port
    except ValueError:
        good = False
    if not good:
        raise ValueError(f"{name}: write it as http://user:password@host:port, SOCKS does not work here")
    return raw


def has_screen() -> bool:
    return sys.platform in ("win32", "darwin") or bool(os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY"))


@dataclass
class Settings:
    token: str = ""
    chats: list[str] = field(default_factory=list)
    brands: list[str] = field(default_factory=lambda: list(DEFAULT_BRANDS))
    cities: list[str] = field(default_factory=lambda: list(DEFAULT_CITIES))
    sites: list[str] = field(default_factory=lambda: [DUBIZZLE])
    auctions: list[str] = field(default_factory=list)
    port: int = 8080
    headless: bool = False
    interval: float = 120.0
    brand_pause: float = 6.0
    feed_interval: float = 20.0
    max_age_hours: float = 72.0
    send_existing: bool = False
    photos: int = 4
    proxy: str | None = None
    tg_proxy: str | None = None
    site_proxies: dict[str, str] = field(default_factory=dict)
    rotate_url: str | None = None
    rotate_gap: float = 120.0

    @classmethod
    def from_env(cls) -> "Settings":
        """Every setting is optional, there may be no .env at all."""
        load_dotenv(ROOT / ".env")
        cities = list(dict.fromkeys(c.strip().lower() for c in os.getenv("CITIES", "").split(",") if c.strip()))
        unknown = [c for c in cities if c not in CITY_NAMES]
        if unknown:
            raise ValueError(f"CITIES: use {', '.join(CITY_NAMES)}, not {', '.join(unknown)}")
        proxy = os.getenv("PROXY", "").strip() or None
        parse_proxies(proxy)
        sites = parse_sites(os.getenv("SITES"))
        if MOBILEDE in sites and not os.getenv("BRIGHTDATA_API_KEY", "").strip():
            if MOBILEDE in os.getenv("SITES", "").lower():
                raise ValueError("SITES: mobilede needs BRIGHTDATA_API_KEY")
            sites.remove(MOBILEDE)
        auctions = parse_auctions(os.getenv("AUCTIONS"))
        site_proxies = {k: _http_proxy(f"PROXY_{k.upper()}") for k in [*sites, *auctions] if k != DUBIZZLE}
        rotate_url = os.getenv("PROXY_ROTATE_URL", "").strip() or None
        if rotate_url and not rotate_url.startswith(("https://", "http://")):
            raise ValueError("PROXY_ROTATE_URL must start with https:// or http://")
        return cls(
            token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            chats=[c.strip() for c in os.getenv("TELEGRAM_CHAT_ID", "").split(",") if c.strip()],
            brands=_slugs("BRANDS", DEFAULT_BRANDS),
            cities=cities or list(DEFAULT_CITIES),
            sites=sites,
            auctions=auctions,
            port=int(_number("APP_PORT", 8080, 1, 65535)),
            headless=_flag("HEADLESS", not has_screen()),
            interval=_number("CHECK_INTERVAL_SEC", 120, 30),
            brand_pause=_number("BRAND_PAUSE_SEC", 6, 1),
            feed_interval=_number("FEED_INTERVAL_SEC", 20, 10),
            max_age_hours=_number("MAX_AGE_HOURS", 72, 0),
            send_existing=_flag("SEND_EXISTING", False),
            photos=int(_number("PHOTOS", 4, 1, 10)),
            proxy=proxy,
            tg_proxy=_http_proxy("TELEGRAM_PROXY"),
            site_proxies={k: v for k, v in site_proxies.items() if v},
            rotate_url=rotate_url,
            rotate_gap=_number("IP_ROTATE_MIN_SEC", 120, 30),
        )


def parse_auctions(raw: str | None) -> list[str]:
    """AUCTIONS from .env: empty or "all" means every auction, "off" means none, otherwise keys separated by commas."""
    value = (raw or "").strip().lower()
    if value in ("", "all"):
        return list(AUCTION_SOURCES)
    if value in ("off", "none", "no", "0"):
        return []
    out = []
    for key in (part.strip() for part in value.split(",")):
        if key and key not in AUCTION_SOURCES:
            raise ValueError(f"AUCTIONS: use {', '.join(AUCTION_SOURCES)}, all or off, not {key!r}")
        if key and key not in out:
            out.append(key)
    return out


def make_auctions(keys: list[str], proxies: dict[str, str] | None = None) -> dict[str, AuctionSource]:
    out = {}
    for key in keys:
        module, name = AUCTION_SOURCES[key]
        try:
            out[key] = getattr(import_module(module), name)((proxies or {}).get(key))
        except Exception as e:  # one broken auction must not stop the program
            log.warning("auction %s cannot be loaded, skipping it: %s", key, describe(e))
    return out


# ---------- small decisions ----------

def clean_lot(lot: Lot, source: str) -> Lot | None:
    """Lot from an auction -> values that are safe to keep and to show: short strings, whole numbers, http links.
    None if there is no lot number."""
    if not isinstance(lot, Lot):
        return None
    lot_id = str(lot.lot_id if lot.lot_id is not None else "").strip()[:LOT_TEXT_MAX]
    if not lot_id:
        return None
    values = {}
    for f in fields(Lot):
        value = getattr(lot, f.name)
        if f.name in LOT_NUMBERS:
            ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            value = int(value) if ok and value >= 0 else None
        elif f.name in LOT_URLS:
            value = value.strip() if isinstance(value, str) else ""
            value = value if value.lower().startswith(("https://", "http://")) and len(value) <= LOT_URL_MAX else ""
        else:
            value = whole_text(" ".join(str(value if value is not None else "").split()))[:LOT_TEXT_MAX]
        values[f.name] = value
    values.update(source=source, lot_id=lot_id, sale_at=sale_time(lot.sale_at), currency=values["currency"] or "USD")
    if not values["title"]:
        values["title"] = " ".join(str(v) for v in (values["year"], values["make"], values["model"]) if v) or lot_id
    return Lot(**values)


def decide(car: Car, known: bool, old_price: int | None, first_pass: bool, s: Settings,
           now: float | None = None) -> tuple[str, int | None] | None:
    """What to report about a listing: (NEW, None), (DROP, old price) or nothing."""
    now = time.time() if now is None else now
    if not known:
        if first_pass:
            return (NEW, None) if s.send_existing else None
        fresh = car.created_at and (now - car.created_at) <= s.max_age_hours * 3600
        return (NEW, None) if fresh else None
    if old_price and car.price and car.price < old_price:
        return DROP, old_price
    return None


def wanted(prefs: Prefs, car: Car, brand: str, event: str) -> bool:
    return not prefs.paused and (prefs.drops or event != DROP) and matches(prefs, car, brand)


def seed_key(brand: str, city: str, site: str = DUBIZZLE, scope: int = 1) -> str:
    """Under this name the database remembers that the first pass over the brand is done."""
    if site != DUBIZZLE:
        return f"{brand}#{site}" + (f"~{scope}" if scope > 1 else "")
    return brand if city in ("dubai", "") else f"{brand}@{city}"


def _merge(fresh: list[Car], older: list[Car]) -> list[Car]:
    """New cars and the ones known before, without repeats, newest first."""
    seen, out = set(), []
    for car in [*fresh, *older]:
        if car.id not in seen:
            seen.add(car.id)
            out.append(car)
    return sorted(out, key=lambda c: c.created_at or 0, reverse=True)[:LATEST_KEEP]


def minutes_since(moment: float | None) -> int:
    return max(1, round((time.time() - (moment or time.time())) / 60))


class Runner:
    def __init__(self, s: Settings, dry: bool = False, data: Path = DATA, store: Store | None = None,
                 site: Dubizzle | None = None, tg: Telegram | None = None, catalog: Catalog | None = None,
                 sources: dict[str, Source] | None = None, rates: Rates | None = None,
                 auctions: dict[str, AuctionSource] | None = None):
        self.s, self.dry = s, dry
        self.store = store or Store(data / "cars.db")
        self.rotator = Rotator(parse_proxies(s.proxy), s.rotate_url, s.rotate_gap)
        self.site = site or Dubizzle(data / "browser", headless=s.headless, proxy=self.rotator.current,
                                     host=s.cities[0] if len(s.cities) == 1 else "uae")
        self.catalog = catalog or Catalog(data / "catalog.json", s.brands, s.cities, s.sites, extra=list(MAKES),
                                          names={m.slug: m.name for m in MAKES.values()}, seed=SEED_FILE)
        self.rates = rates or Rates(self.store)
        self.catalog.rates = self.rates.aed  # one dictionary, so new rates get into the catalog too
        if tg is None and s.token and s.chats:
            tg = Telegram(s.token, s.photos, s.tg_proxy)
        self.latest: dict[str, list[Car]] = {}
        self.user = User(self.store, self.catalog, self.latest, None if dry else tg, s.chats, s.auctions)
        self.found = FoundCsv(data / "found.csv")
        self.mail = asyncio.Event()  # there is a new message for Telegram
        self.api: WebApi | None = None
        self.sources = {k: make_source(k, s.site_proxies.get(k)) for k in s.sites if k != DUBIZZLE} \
            if sources is None else sources
        for source in self.sources.values():
            source.bind(self.store)
        self.auctions = make_auctions(s.auctions, s.site_proxies) if auctions is None else auctions
        self.blocks = 0
        self.polls = 0
        self.feed_found = 0
        self.catalog_dirty = False
        self.need_page: set[str] = set()  # dubizzle brands waiting for the first visit to their page
        self.down_cycles = 0
        self.down_since: float | None = None

    @property
    def tg(self) -> Telegram | None:
        return self.user.tg if self.user.telegram else None

    # ---------- what the settings ask for ----------

    def tracked(self, site: str) -> list[str]:
        """Brands to look for on this site. Empty if the site is switched off in the app."""
        prefs = self.user.prefs()
        return [b for b in self.catalog.brands if b in prefs.brands] if site in prefs.sites else []

    def wants(self) -> dict:
        """Models by brand (None means the whole brand) and the lowest price, for sources that can ask for them."""
        prefs = self.user.prefs()
        return {"models": {brand: set(models) if mode == "only" else None
                           for brand, (mode, models) in prefs.brands.items()}, "price_min": prefs.price_min}

    def auction_brands(self, source: str) -> list[str]:
        auc = auction_filter(self.user.prefs())
        return [b for b in self.catalog.brands if b in auc.brands] if source in auc.sources else []

    # ---------- reporting ----------

    async def notify(self, key: str, **kw) -> None:
        """Service message in Telegram. Nothing depends on whether it was delivered."""
        if self.tg:
            await self.tg.notice(t(self.user.prefs().lang, key, **kw), self.s.chats)

    async def deliver(self, car: Car, brand: str, event: str, was: int | None) -> bool:
        """Reports a car if it passes the filters: the log, found.csv and a message for Telegram (see post)."""
        prefs = self.user.prefs()
        if not wanted(prefs, car, brand, event):
            return False
        text = caption(car, event, was, prefs.currency, self.rates.aed, prefs.lang)
        if self.dry:
            print("\n" + plain(text) + "\n")
            return True
        log.info("%s: %s, %s, %s", "price drop" if event == DROP else "new car", car.title,
                 amount(car.price, car.currency) if car.price else "no price", car.url)
        if self.tg:
            self.store.put_message(car, text)
            self.mail.set()
        self.found.add(car, event)
        return True

    async def post(self, once: bool = False) -> None:
        """Sends the messages about cars one by one. Neither the sites nor found.csv wait for Telegram: while it does
        not answer, the messages stay in the database and the pauses between the tries grow."""
        fails = 0
        while True:
            message = self.store.next_message()
            if not message:
                if once:
                    return
                self.mail.clear()
                await self.mail.wait()
                continue
            number, car, text = message
            try:
                done = await self.tg.send(car, text, self.s.chats) or self.tg.rejected
            except Exception as e:
                log.warning("Telegram: %s", self.tg.describe(e))
                done = False
            if done:
                self.store.drop_message(number)
                fails = 0
                await asyncio.sleep(SEND_GAP)
                continue
            if once:
                log.warning("Telegram did not take a message, the rest will be sent on the next start")
                return
            pause = min(SEND_RETRY_MIN * 2 ** min(fails, 6), SEND_RETRY_MAX)
            fails += 1
            log.warning("Telegram did not take a message, next try in %d min. New cars are written to found.csv as usual",
                        round(pause / 60))
            await asyncio.sleep(pause)

    async def offer(self, brand: str, car: Car, first_pass: bool) -> int:
        """Decides what to do with one listing. 1 if it was reported."""
        known, old_price = self.store.price(car.id, car.site)
        verdict = decide(car, known, old_price, first_pass, self.s)
        reported = False
        if verdict:
            try:
                reported = await self.deliver(car, brand, *verdict)
            except Exception as e:
                log.error("%s: %s", car.url, e)
                return 0  # not remembered, so the next pass will try again
        self.store.remember(brand, car)
        return int(reported)

    def unseeded(self, key: str, now: float, stale: float = STALE_AFTER) -> bool:
        """The brand was never checked here or not for a long time: this pass only remembers what is on the site."""
        if not self.store.has_brand(key):
            return True
        at = self.store.polled_at(key)
        return at is not None and now - at > stale

    def seeded(self, keys: list[str], now: float) -> None:
        for key in keys:
            self.store.mark_brand(key)
        self.store.touch(keys, now)

    # ---------- sites other than dubizzle ----------

    def model_of(self, brand: str, car: Car) -> str:
        """Model of the catalog for a listing. A new one with a clear name ("Urus") is added to the catalog."""
        slug = car.model_slug or self.catalog.model_slug(brand, f"{car.model} {car.specs}") \
            or self.catalog.model_slug(brand, car.model)
        name = (car.model or "").strip()
        if slug or not EXTRA_MODEL.fullmatch(name) or name.lower() in NOT_MODELS \
                or sum(ch.isalpha() for ch in name) < 3:
            return slug
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if self.catalog.add_model(brand, slug, name):
            log.info("%s: model %s added to the catalog (found on %s)", brand, name, SITES[car.site].name)
            self.catalog_dirty = True
        return slug

    def prepare(self, source: str, brand: str, cars: list[Car], now: float) -> list[Car]:
        """Adds what the site does not tell: price in dirhams, model of the catalog, time of posting."""
        out = []
        for car in cars:
            created = car.created_at
            if not created and not self.store.price(car.id, source)[0]:
                created = int(now)  # no time on the site: the moment we saw it first
            car = replace(car, site=source, price_aed=self.rates.to_aed(car.price, car.currency),
                          brand_slug=car.brand_slug or brand, created_at=created)
            out.append(replace(car, model_slug=self.model_of(brand, car)))
        if self.catalog_dirty:
            self.catalog_dirty = False
            self.catalog.save()
        return out

    async def check_site(self, source: Source, brand: str, cars: list[Car]) -> int:
        """Listings of one brand from one pass. Returns how many were reported."""
        site, now = source.key, time.time()
        key = seed_key(brand, "", site, source.scope)
        first_pass = self.unseeded(key, now, getattr(source, "stale_after", STALE_AFTER)) \
            or brand in getattr(source, "requery", ())
        if not first_pass:
            fresh = [c for c in cars if not self.store.price(c.id, site)[0]]
            read = {c.id: c for c in await asyncio.gather(*(self._enrich(source, c) for c in fresh))}
            cars = [read.get(c.id, c) for c in cars]
        cars = self.prepare(site, brand, cars, time.time())
        slot = latest_key(site, brand)
        # a source with a request limit does not see every brand in each pass, keep what was found before
        self.latest[slot] = _merge(cars, self.latest.get(slot, [])) if source.paid else cars
        found = 0
        for car in reversed(cars):
            found += await self.offer(brand, car, first_pass)
        self.seeded([key], now)
        if found or first_pass:
            log.info("%s, %s: %d on the page, %d reported%s", SITES[site].name, brand, len(cars), found,
                     " (first pass, only remembered)" if first_pass and not self.s.send_existing else "")
        return found

    @staticmethod
    async def _enrich(source: Source, car: Car) -> Car:
        try:
            return await asyncio.wait_for(source.enrich(car), ENRICH_TIMEOUT) or car
        except Exception as e:
            log.info("%s: cannot read listing %s: %s", source.key, car.id, describe(e))
            return car

    async def watch(self, source: Source, once: bool = False) -> None:
        """Endless loop of one site. A failure makes the pauses longer and does not touch the other sites."""
        name, fails, down_since = SITES[source.key].name, 0, None
        while True:
            await source.ready()
            started = time.monotonic()
            brands = self.tracked(source.key)
            if not brands or (source.paid and self.user.prefs().paused):
                if once:
                    return
                await asyncio.sleep(IDLE_PAUSE)
                continue
            if hasattr(source, "tune"):
                source.tune(self.wants(), self.catalog)
            try:
                results = await source.poll(brands)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                results = {brand: e for brand in brands}
            passed = seen = reported = 0
            for brand, cars in results.items():
                if isinstance(cars, Exception):
                    log.warning("%s, %s: no listings: %s", name, brand, describe(cars))
                    continue
                passed, seen = passed + 1, seen + len(cars)
                try:
                    reported += await self.check_site(source, brand, cars)
                except Exception as e:
                    log.exception("%s, %s: error: %s", name, brand, e)
            if once:
                log.info("%s: %d of %d brands read, %d cars on the pages, %d reported", name, passed, len(brands), seen,
                         reported)
                return
            pause = source.interval
            if passed:
                if fails > DOWN_NOTICE_AFTER:
                    await self.notify("site_back", name=name, minutes=minutes_since(down_since))
                fails, down_since = 0, None
            elif results:  # an empty answer is not a failure: nothing to ask for or the request limit
                fails += 1
                down_since = down_since or time.time()
                pause = min(source.interval * 2 ** min(fails, 6), SITE_BACKOFF_MAX)
                if fails == DOWN_NOTICE_AFTER + 1:
                    await self.notify("site_down", name=name)
            await asyncio.sleep(max(1.0, pause * random.uniform(0.85, 1.15) - (time.monotonic() - started)))

    # ---------- auctions ----------

    def take_lots(self, source: AuctionSource, lots, brands: list[str], now: float | None = None) -> tuple[int, int]:
        """Saves the lots of one pass. Returns how many were kept and how many of them are new."""
        if not isinstance(lots, (list, tuple)):
            raise TypeError(f"poll returned {type(lots).__name__} instead of a list of lots")
        now = time.time() if now is None else now
        kept = {}
        for raw in lots:
            lot = clean_lot(raw, source.key)
            if lot and lot.brand_slug in brands and not (lot.sale_at and lot.sale_at <= now):
                kept.setdefault(lot.lot_id, lot)
        return len(kept), self.store.keep_lots(list(kept.values()), now)

    async def auction_pass(self, source: AuctionSource, brands: list[str]) -> None:
        await source.start()
        lots = await asyncio.wait_for(source.poll(list(brands)), AUCTION_TIMEOUT)
        log.info("%s: %d active lots, %d new", source.name or source.key, *self.take_lots(source, lots, brands))

    async def watch_auction(self, source: AuctionSource, once: bool = False) -> None:
        """Endless loop of one auction: lots of the chosen brands go to the database, the app shows them."""
        name, fails, down_since = source.name or source.key, 0, None
        interval = max(AUCTION_MIN_INTERVAL, float(source.interval or 0))
        while True:
            started = time.monotonic()
            brands = self.auction_brands(source.key)
            try:
                if brands:
                    await self.auction_pass(source, brands)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                fails += 1
                down_since = down_since or time.time()
                pause = min(interval * 2 ** min(fails, 6), max(interval, AUCTION_BACKOFF_MAX))
                pause *= random.uniform(0.85, 1.15)
                self.user.auction_down[source.key] = time.time() + pause  # the app explains why there are no lots
                log.warning("%s: no lots: %s%s", name, describe(e),
                            "" if once else f", next try in {max(1, round(pause / 60))} min")
                if fails == DOWN_NOTICE_AFTER + 1:
                    await self.notify("auction_down", name=name)
            else:
                if fails > DOWN_NOTICE_AFTER:
                    await self.notify("auction_back", name=name, minutes=minutes_since(down_since))
                fails, down_since, pause = 0, None, interval * random.uniform(0.85, 1.15)
                self.user.auction_down.pop(source.key, None)
            if once:
                return
            pause = max(1.0, pause - (time.monotonic() - started))
            if fails:
                await asyncio.sleep(pause)
            else:
                await self.rest(source, pause, brands)

    async def rest(self, source: AuctionSource, seconds: float, asked: list[str]) -> None:
        """Pause between passes. Brands switched on in the app meanwhile are asked for at once."""
        end, asked = time.monotonic() + seconds, set(asked)
        while (left := end - time.monotonic()) > 0:
            await asyncio.sleep(min(left, IDLE_PAUSE))
            fresh = [b for b in self.auction_brands(source.key) if b not in asked]
            if fresh:
                asked.update(fresh)
                try:
                    await self.auction_pass(source, fresh)
                except Exception as e:
                    log.warning("%s: no lots: %s", source.name or source.key, describe(e))

    def clean_lots(self) -> int:
        try:
            gone = self.store.cleanup_lots()
        except Exception as e:
            log.warning("old lots were not deleted: %s", e)
            return 0
        if gone:
            log.info("auctions: %d old lots deleted", gone)
        return gone

    # ---------- dubizzle ----------

    async def learn(self, brand: str, data: dict) -> None:
        """The page of a brand has the list of its models."""
        try:
            name, models = models_from(data, brand)
            if self.catalog.learn(brand, name, models):
                self.catalog.save()
        except Exception as e:
            log.warning("%s: cannot read the list of models: %s", brand, e)

    async def check_brand(self, brand: str) -> int:
        data = await self.site.brand_data(brand)
        found, total = cars_from(data)
        await self.learn(brand, data)
        return await self.take(brand, found, total)

    async def take(self, brand: str, cars: list[Car], total, feed: bool = False) -> int:
        """Listings of one brand from its page or from the common feed. Returns how many were reported."""
        now = time.time()
        # Chosen cities have a first pass of their own, the other emirates go together with Dubai
        keys = {city: seed_key(brand, city) for city in ["", *self.s.cities]}
        first = {city for city, key in keys.items() if self.unseeded(key, now)}
        if feed and first:
            # The feed may have no cars of this brand at all, so the first pass is done on the page of the brand
            self.need_page.add(brand)
            return 0
        self.latest[brand] = _merge(cars, self.latest.get(brand, [])) if feed else cars
        found = 0
        for car in reversed(cars):
            found += await self.offer(brand, car, (car.city if car.city in self.s.cities else "") in first)
        self.seeded(list(dict.fromkeys(keys.values())), now)
        if not feed:
            log.info("dubizzle, %s: %s on the site, %d on the page, %d reported%s", brand, total, len(cars), found,
                     " (first pass, only remembered)" if first and not self.s.send_existing else "")
        return found

    async def feed_cycle(self) -> int:
        """One request for the common feed instead of a page per brand. Returns 1 if the feed was read."""
        if self.site.running and self.site.requests >= FRESH_SESSION_AFTER:
            log.info("dubizzle: %d requests in this session, starting a new one", self.site.requests)
            await self.restart_site(fresh=True)
        for attempt in range(2):
            try:
                cars, _ = cars_from(await self.site.feed_data())
                self.blocks = 0
                break
            except Blocked as e:
                self.blocks += 1
                log.warning("dubizzle: no listings%s: %s", " (the site asks for a check)" if e.captcha else "", e)
                if not attempt and e.captcha and await self.change_ip():
                    continue
                if self.blocks >= BLOCKS_BEFORE_RESTART or not self.site.running:
                    if not await self.change_ip(renew=False):
                        await self.restart_site()
                return 0
            except Exception as e:
                log.exception("dubizzle: error in the feed: %s", e)
                return 0
        else:
            return 0
        brands, found = self.tracked(DUBIZZLE), 0
        for brand in brands:
            try:
                found += await self.take(brand, [c for c in cars if c.brand_slug == brand], None, feed=True)
            except Exception as e:
                log.exception("dubizzle, %s: error: %s", brand, e)
        self.polls += 1
        self.feed_found += found
        if self.polls % HEARTBEAT_EVERY == 0:
            log.info("dubizzle: %d passes of the feed, %d cars reported in the last %d", self.polls, self.feed_found,
                     HEARTBEAT_EVERY)
            self.feed_found = 0
        self.need_page &= set(brands)
        waiting = [b for b in brands if b in self.need_page]
        if waiting:
            if await self.visit(waiting[0]):
                self.need_page.discard(waiting[0])
        elif brands and self.polls % BRAND_PAGE_EVERY == 0:
            # From time to time the page of one brand: new models, latest cars of rare brands, anything the feed missed
            await self.visit(brands[(self.polls // BRAND_PAGE_EVERY - 1) % len(brands)])
        return 1

    async def visit(self, brand: str) -> bool:
        try:
            await self.check_brand(brand)
        except Blocked as e:
            log.info("dubizzle, %s: the page was not read (%s), will try later", brand, e)
            return False
        except Exception as e:
            log.warning("dubizzle, %s: error: %s", brand, e)
            return False
        return True

    async def cycle(self) -> int:
        """Pages of all tracked brands one by one. Returns how many were read."""
        passed = 0
        for i, brand in enumerate(self.tracked(DUBIZZLE)):
            if i:
                await asyncio.sleep(random.uniform(self.s.brand_pause * 0.7, self.s.brand_pause * 1.3))
            for attempt in range(2):
                try:
                    await self.check_brand(brand)
                    self.blocks = 0
                    passed += 1
                except Blocked as e:
                    self.blocks += 1
                    log.warning("dubizzle: no listings%s: %s", " (the site asks for a check)" if e.captcha else "", e)
                    if not attempt and e.captcha and await self.change_ip():
                        continue
                    if self.blocks >= BLOCKS_BEFORE_RESTART or not self.site.running:
                        if not await self.change_ip(renew=False) and not await self.restart_site():
                            return passed
                except Exception as e:
                    log.exception("dubizzle, %s: error: %s", brand, e)
                break
        return passed

    async def next_pause(self, passed: int, elapsed: float) -> float:
        """Seconds until the next pass. While the site refuses, every pause is twice as long as the previous one."""
        if passed:
            if self.down_cycles:
                log.info("dubizzle answers again after %d min", minutes_since(self.down_since))
            if self.down_cycles >= DOWN_NOTICE_AFTER:
                await self.notify("dubizzle_back", minutes=minutes_since(self.down_since))
            self.down_cycles, self.down_since = 0, None
            return max(5.0, self.s.feed_interval * random.uniform(0.85, 1.15) - elapsed)
        self.down_cycles += 1
        self.down_since = self.down_since or time.time()
        pause = min(self.s.interval * 2 ** min(self.down_cycles, 6), BACKOFF_MAX) * random.uniform(0.85, 1.15)
        log.warning("dubizzle did not answer (attempt %d), next try in %d min", self.down_cycles,
                    max(1, round(pause / 60)))
        if self.down_cycles == DOWN_NOTICE_AFTER:
            await self.notify("dubizzle_down")
        return pause

    async def change_ip(self, renew: bool = True) -> bool:
        """Moves to another proxy if .env has them. renew=False skips the link that changes the IP."""
        r = self.rotator
        if not r.enabled or (not renew and len(r.proxies) < 2):
            return False
        left = r.wait_left()
        if left:
            log.info("the IP was changed not long ago, the next change is possible in %d s", round(left))
            return False
        try:
            now = await r.change(renew)
        except Exception as e:
            log.warning("cannot change the IP: %s", e)
            return False
        log.warning("dubizzle: the IP was changed, requests go %s", now)
        self.site.proxy = r.current
        return await self.restart_site(fresh=True)

    async def restart_site(self, fresh: bool = False) -> bool:
        try:
            await self.site.restart(fresh)
        except Exception as e:
            log.warning("the browser did not restart (%s), will try again", describe(e))
            return False
        self.blocks = 0
        return True

    async def start_site(self, once: bool) -> None:
        """Opens the browser for the first time. Tries until it works or dubizzle is switched off in the app."""
        delay = START_RETRY_MIN
        while self.tracked(DUBIZZLE):
            try:
                await self.site.start()
                return
            except Exception as e:
                text = describe(e)
                if "Executable doesn't exist" in str(e):
                    text = "Chromium is not installed, run install.bat or install.sh"
                log.warning("dubizzle: the browser did not open the site (%s)%s", text,
                            "" if once else f", next try in {delay} s")
                if await self.change_ip(renew=False) or once:  # the address may be dead, take the next one
                    return
                await self.rest_dubizzle(delay)
                delay = min(delay * 2, START_RETRY_MAX)

    async def rest_dubizzle(self, seconds: float) -> None:
        """Pause between passes. It ends at once when dubizzle is switched off, so the window does not stay open."""
        while seconds > 0 and self.tracked(DUBIZZLE):
            await asyncio.sleep(min(seconds, IDLE_PAUSE))
            seconds -= IDLE_PAUSE

    async def watch_dubizzle(self, once: bool = False) -> None:
        """First the pages of all brands (models, latest cars, the first pass), then the common feed."""
        pages_read, opened = 0, False
        while True:
            if not self.tracked(DUBIZZLE):  # switched off in the app: the browser window is not needed
                await self.site.close()
                if once:
                    return
                pages_read, opened = 0, False
                await asyncio.sleep(IDLE_PAUSE)
                continue
            if not opened and not self.site.running:  # later failures are handled inside the passes
                await self.start_site(once)
                if not self.site.running:
                    if once:
                        return
                    continue
            opened = True
            started = time.monotonic()
            if pages_read:
                passed = await self.feed_cycle()
            else:
                passed = pages_read = await self.cycle()
            if once:
                return
            await self.rest_dubizzle(await self.next_pause(passed, time.monotonic() - started))

    # ---------- background work ----------

    async def keep_rates(self) -> None:
        while True:
            try:
                if await self.rates.refresh():
                    self.catalog.save()  # the app takes the rates from the catalog
                    log.info("exchange rates updated: 1 EUR = %.2f AED", self.rates.aed["EUR"])
            except Exception as e:
                log.warning("exchange rates were not saved: %s", e)
            await asyncio.sleep(RATES_EVERY)

    async def keep_auctions_clean(self) -> None:
        while True:
            await asyncio.sleep(AUCTION_CLEANUP_EVERY)
            self.clean_lots()

    async def keep_found(self) -> None:
        while True:
            await asyncio.sleep(FOUND_EVERY)
            try:
                self.found.flush()
            except Exception as e:
                log.warning("found.csv was not updated: %s", e)

    # ---------- start and stop ----------

    async def check_telegram(self) -> bool:
        """Whether Telegram answers. A wrong token switches it off, everything else keeps working."""
        if not self.tg:
            if not self.dry:
                log.info("Telegram is off, fill in TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env to get messages")
            return False
        try:
            me = await self.tg.me()
        except TelegramError as e:
            if e.code not in (401, 404):
                log.warning("Telegram answered with an error: %s", self.tg.describe(e))
                return False
            log.error("Telegram did not accept TELEGRAM_BOT_TOKEN, working without Telegram. Check the token in .env")
            tg, self.user.tg = self.user.tg, None
            await tg.close()
        except Exception as e:
            log.warning("Telegram does not answer now (%s), messages will be sent when it does", self.tg.describe(e))
        else:
            log.info("Telegram: bot @%s, chat %s", me.get("username"), ", ".join(self.s.chats))
            return True
        return False

    async def hello(self) -> None:
        """Message about the start, it also shows that the token and the chat are right."""
        if not self.tg:
            return
        prefs = self.user.prefs()
        lang, nothing = prefs.lang, t(prefs.lang, "sum_nothing")
        names = [b.name for b in self.catalog.brands.values() if b.slug in prefs.brands]
        sites = [SITES[k].name for k in self.s.sites if k in prefs.sites]
        text = t(lang, "started", brands=", ".join(names) or nothing, sites=", ".join(sites) or nothing)
        if DUBIZZLE in prefs.sites:
            area = city_name(self.s.cities[0], lang) if len(self.s.cities) == 1 else uae_area(prefs, lang)
            text += t(lang, "started_area", area=area)
        if not await self.tg.notice(text, self.s.chats):
            log.warning("Telegram: no message was delivered. Check TELEGRAM_CHAT_ID and press Start in the chat with "
                        "your bot")

    async def open_app(self, browser: bool) -> WebApi:
        api = WebApi(self.user, WEBAPP, self.s.port)
        try:
            await api.start()
        except OSError as e:
            raise SystemExit(f"Port {self.s.port} is busy ({e.strerror or e}). Is the parser already running? "
                             f"If not, choose another port: --port {self.s.port + 1}") from None
        log.info("app: %s (Ctrl+C stops the program)", api.url)
        if browser and has_screen():
            # a thread, because some browsers block the call until they are closed
            threading.Thread(target=webbrowser.open, args=(api.url,), daemon=True).start()
        return api

    def loop_error(self, loop: asyncio.AbstractEventLoop, context: dict) -> None:
        """Errors that asyncio has nobody to give to. Dropped connections are usual on Windows and need no traceback."""
        message, error = context.get("message", ""), context.get("exception")
        source = f"{message} {context.get('future')}"
        if self.api and message == "Accept failed on a socket":  # after this the port is closed for good
            self.api.reopen()
        elif isinstance(error, OSError) and ("_call_connection_lost" in source or "accept_coro" in source):
            log.debug("a connection was dropped: %s", error)
        else:
            loop.default_exception_handler(context)

    def log_watched(self) -> None:
        prefs = self.user.prefs()
        lots = auction_filter(prefs).sources
        on, off = [], []
        for key in self.s.sites:
            (on if key in prefs.sites else off).append(SITES[key].name)
        for key, auction in self.auctions.items():
            (on if key in lots else off).append(auction.name or key)
        log.info("watching: %s", ", ".join(on) or "nothing, switch on a site in the app")
        if off:
            log.info("switched off in the app: %s", ", ".join(off))

    async def run(self, once: bool = False, ui: bool = False, browser: bool = True) -> None:
        asyncio.get_running_loop().set_exception_handler(self.loop_error)
        try:
            self.catalog.fill_up()
            self.catalog.save()
            if not once:
                self.api = await self.open_app(browser)
            greet = await self.check_telegram() and not once
            if ui:
                await asyncio.Event().wait()
            self.log_watched()
            if any(self.rotator.proxies):
                log.info("dubizzle: requests go %s, %d addresses", where(self.rotator.current),
                         len(self.rotator.proxies))
            if not self.dry:
                log.info("new cars are written to %s", self.found.path)
            self.clean_lots()
            if greet:
                await self.hello()
            if await self.rates.refresh():
                self.catalog.save()
            async with asyncio.TaskGroup() as jobs:
                for source in self.sources.values():
                    jobs.create_task(self.watch(source, once))
                if DUBIZZLE in self.s.sites:
                    jobs.create_task(self.watch_dubizzle(once))
                for auction in self.auctions.values():
                    jobs.create_task(self.watch_auction(auction, once))
                if not once:
                    jobs.create_task(self.keep_rates())
                    jobs.create_task(self.keep_found())
                    jobs.create_task(self.keep_auctions_clean())
                    if self.tg:
                        jobs.create_task(self.post())
            if self.tg:
                await self.post(once=True)
        finally:
            if self.api:
                with suppress(Exception):
                    await self.api.close()
            for task in list(self.user.sending):
                task.cancel()
            await self.site.close()
            for source in [*self.sources.values(), *self.auctions.values()]:
                with suppress(Exception):
                    await source.close()
            if self.user.tg:
                await self.user.tg.close()
            self.found.close()
            self.store.close()


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m carbot.main",
                                 description="Watches car listings and auctions and shows them in a local web app")
    ap.add_argument("--once", action="store_true", help="one pass over all sites and auctions, then exit (no app)")
    ap.add_argument("--dry", action="store_true",
                    help="print found cars here instead of writing them to found.csv and sending to Telegram")
    ap.add_argument("--ui", action="store_true", help="only the app, no requests to the sites")
    ap.add_argument("--no-browser", action="store_true", help="do not open the app in the browser")
    ap.add_argument("--port", type=int, metavar="N", help="port of the app, 8080 by default")
    args = ap.parse_args()
    if args.once and args.ui:
        ap.error("--once and --ui do not work together")
    if args.port is not None and not 1 <= args.port <= 65535:
        ap.error("--port must be from 1 to 65535")
    for stream in (sys.stdout, sys.stderr):
        with suppress(AttributeError, ValueError):
            stream.reconfigure(errors="replace")  # an old console may not have some letters
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    try:
        s = Settings.from_env()
    except ValueError as e:
        raise SystemExit(f"Error in .env: {e}") from None
    s.port = args.port or s.port
    if (args.once or args.dry) and MOBILEDE in s.sites:
        s.sites.remove(MOBILEDE)
        log.info("mobile.de is skipped in --once and --dry, its requests are counted")
    idle = {} if args.ui else None
    try:
        asyncio.run(Runner(s, args.dry, sources=idle, auctions=idle).run(args.once, args.ui, not args.no_browser))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
