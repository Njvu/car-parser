"""mobile.de (Germany) through Bright Data: web_fetch of their MCP server returns the search page for us.

Bright Data counts requests, so the module is careful with them:
- one request every MOBILEDE_EVERY_MIN minutes, this is also the delay for German listings;
- one request is one search page (about 20 fresh listings): rare brands and the chosen models of common brands share a
  request, a common brand that is wanted as a whole gets every third request;
- the lowest price from the settings goes into the request, so the page is not filled with cheaper cars;
- no more than the limit in the last WINDOW_DAYS days, the counter is kept in the database;
- if the counter cannot be read or saved, nothing is sent; a second copy with the same database stays silent;
- reading the rest of a long page (snapshot_id/start) is not counted by Bright Data.
The key is sent in a header and never gets into addresses or the log.
"""
import asyncio
import json
import logging
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from carbot.brands import MAKES, MOBILEDE
from carbot.parser import Car
from carbot.sources import Source, SourceError

MCP_URL = "https://mcp.brightdata.com/mcp"
SEARCH = "https://suchen.mobile.de/fahrzeuge/search.html"
DETAIL = "https://suchen.mobile.de/fahrzeuge/details.html?id={}"
PHOTO = "https://{}?rule=mo-1600"
# Common brands. Wanted as a whole they get a request of their own, otherwise rare cars would not fit on the page.
HEAVY = ("porsche", "mercedes-benz", "bmw", "audi", "volvo", "tesla", "land-rover")
LANE_MAX = 12  # brands and models in one address
WINDOW_DAYS = 31
MAX_LIMIT = 4900  # per WINDOW_DAYS, a little below a plan with 5000 requests a month
MIN_EVERY = -(-WINDOW_DAYS * 86400 // MAX_LIMIT)  # 547 s, more often would break the limit
DEFAULT_EVERY_MIN = 10
PRICE_MARGIN = 0.97  # ask for slightly cheaper cars too: exchange rates and rounding must not cut a match
MODELS_FILE = Path(__file__).resolve().parent.parent / "mobilede_models.json"
MAX_CHUNKS = 80  # parts of a long page, 40 000 characters each
CALL_TIMEOUT = 90
STALE_MIN = 6 * 3600  # same as STALE_AFTER in main
BY_NAME = {m.name.lower(): m.slug for m in MAKES.values() if m.slug in MOBILEDE}
NOT_MODEL = {"andere", "other", "sonstige"}
SPONSORED = {"topOfPage", "topInCategory"}
PUSH = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
WHEN = re.compile(r'"(\d{1,2})\.(\d{1,2})\.(\d{4}), (\d{1,2}):(\d{2})"')
log = logging.getLogger(__name__)


def every() -> float:
    """Seconds between requests: MOBILEDE_EVERY_MIN, but not less than MIN_EVERY."""
    try:
        minutes = float(os.getenv("MOBILEDE_EVERY_MIN", str(DEFAULT_EVERY_MIN)))
    except ValueError:
        minutes = DEFAULT_EVERY_MIN
    return max(float(MIN_EVERY), minutes * 60 if minutes > 0 else DEFAULT_EVERY_MIN * 60)


def _load_models() -> dict[str, list]:
    try:
        data = json.loads(MODELS_FILE.read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if k in MOBILEDE and isinstance(v, list)}
    except (OSError, ValueError):
        log.warning("mobile.de: cannot read %s, common brands will be requested as a whole", MODELS_FILE.name)
        return {}


MODEL_REFS = _load_models()  # brand -> [[id, name, group id, is a group], ...]


def _english(name: str) -> str:
    """Model name on mobile.de -> as in the catalog: "G-Klasse" -> "G-Class", "TT (alle)" -> "TT"."""
    return re.sub(r"\s*\(alle\)$", "", re.sub(r"-?Klasse\b", "-Class", name)).strip()


def model_tokens(brand: str, slugs, catalog) -> tuple[str, ...] | None:
    """Models of the catalog -> ms= parts of the address ("17200;;12;" is the G-Klasse group, "20100;3;;" is a model).
    None if some model is unknown to mobile.de: then the whole brand is requested."""
    rows = MODEL_REFS.get(brand)
    if not rows or not slugs or catalog is None:
        return None
    make = MOBILEDE[brand]
    slug_of = {}
    for mid, name, parent, group in rows:
        try:
            slug_of[(mid, group)] = catalog.model_slug(brand, _english(str(name)))
        except Exception:
            slug_of[(mid, group)] = ""
    out = []
    for want in sorted(slugs):
        found, groups = [], set()
        for mid, name, parent, group in rows:
            if not group:
                continue
            kids = [slug_of[(k, False)] for k, _, p, g in rows if p == mid and not g]
            mapped = [k for k in kids if k]
            if slug_of[(mid, True)] == want or (mapped and all(k == want for k in mapped)):
                found.append(f"{make};;{mid};")
                groups.add(mid)
        for mid, name, parent, group in rows:
            if not group and parent not in groups and slug_of[(mid, False)] == want:
                found.append(f"{make};{mid};;")
        if not found:
            return None
        out += found
    out = list(dict.fromkeys(out))
    return tuple(out) if len(out) <= LANE_MAX else None


class Lane(tuple):
    """One search address: its brands (to sort the listings out) and the ms= parts."""

    def __new__(cls, brands: tuple[str, ...], tokens: tuple[str, ...]):
        return super().__new__(cls, (tuple(brands), tuple(tokens)))

    @property
    def brands(self) -> tuple[str, ...]:
        return self[0]

    @property
    def tokens(self) -> tuple[str, ...]:
        return self[1]


def plan(brands: list[str], models: dict | None = None, catalog=None) -> tuple[list[Lane], list[Lane], dict[str, str]]:
    """Brands and chosen models -> common requests, requests of whole common brands and what was asked for each brand."""
    models = models or {}
    parts: list[tuple[str, str]] = []
    flood: list[Lane] = []
    sig: dict[str, str] = {}
    for brand in dict.fromkeys(brands):
        if brand not in MOBILEDE:
            continue
        tokens = None
        if brand in HEAVY:
            chosen = models.get(brand)
            tokens = model_tokens(brand, chosen, catalog) if chosen else None
            if tokens is None:
                flood.append(Lane((brand,), (f"{MOBILEDE[brand]};;;",)))
                sig[brand] = "*"
                continue
        tokens = tokens or (f"{MOBILEDE[brand]};;;",)
        sig[brand] = ",".join(tokens)
        parts += [(brand, t) for t in tokens]
    main = []
    for i in range(0, len(parts), LANE_MAX):
        chunk = parts[i:i + LANE_MAX]
        main.append(Lane(tuple(dict.fromkeys(b for b, _ in chunk)), tuple(t for _, t in chunk)))
    return main, flood, sig


def pick(main: list[Lane], flood: list[Lane], turn: int) -> Lane:
    """Two of three requests are common ones, every third one is for a whole common brand."""
    if not flood:
        return main[turn % len(main)]
    if not main:
        return flood[turn % len(flood)]
    k, slot = divmod(turn, 3)
    return main[(2 * k + slot) % len(main)] if slot < 2 else flood[k % len(flood)]


def search_url(lane: Lane, price_eur: int | None = None) -> str:
    makes = "&".join("ms=" + t.replace(";", "%3B") for t in lane.tokens)
    price = f"&p={int(price_eur)}%3A" if price_eur else ""
    return f"{SEARCH}?dam=false&isSearchRequest=true&{makes}{price}&s=Car&sb=doc&od=down&vc=Car"


# ---------- request counter ----------

class Budget:
    """Requests per day (UTC), time of the last one and the turn, kept as one record in the database.
    An error of the database is not hidden: without a working counter nothing is sent."""
    KEY = "mobilede:budget"

    def __init__(self, limit: int, store=None):
        self.limit = limit
        self.store = store
        self.mem = ""

    def _load(self) -> dict:
        if self.store is not None:
            try:
                raw = self.store.get_meta(self.KEY)
            except Exception as e:
                raise SourceError(f"mobile.de: cannot read the request counter ({type(e).__name__}), nothing was sent") from None
        else:
            raw = self.mem
        if not raw:
            return {"days": {}, "last": 0.0, "turn": 0, "sigs": {}}
        try:
            data = json.loads(raw)
            if not isinstance(data, dict) or not isinstance(data.get("days", {}), dict):
                raise ValueError
            sigs = data.get("sigs") if isinstance(data.get("sigs"), dict) else {}
            return {"days": data.get("days", {}), "last": float(data.get("last") or 0),
                    "turn": int(data.get("turn") or 0), "sigs": {str(k): str(v) for k, v in sigs.items()}}
        except (ValueError, TypeError):
            raise SourceError("mobile.de: the request counter in the database is broken, nothing was sent") from None

    def _save(self, data: dict) -> None:
        raw = json.dumps(data, sort_keys=True)
        if self.store is not None:
            try:
                self.store.set_meta(self.KEY, raw)
            except Exception as e:
                raise SourceError(f"mobile.de: cannot save the request counter ({type(e).__name__}), nothing was sent") from None
        else:
            self.mem = raw

    @staticmethod
    def _window(days: dict, today: date) -> dict[str, int]:
        start = today - timedelta(days=WINDOW_DAYS - 1)
        out = {}
        for day, count in days.items():
            try:
                if date.fromisoformat(day) >= start and int(count) > 0:
                    out[day] = int(count)
            except (TypeError, ValueError):
                continue
        return out

    def days(self, today: date | None = None) -> dict[str, int]:
        return self._window(self._load()["days"], today or datetime.now(timezone.utc).date())

    def used(self, today: date | None = None) -> int:
        return sum(self.days(today).values())

    def left(self, today: date | None = None) -> int:
        return max(0, self.limit - self.used(today))

    def last(self) -> float:
        return self._load()["last"]

    def turn(self) -> int:
        return self._load()["turn"]

    def sigs(self) -> dict[str, str]:
        return self._load()["sigs"]

    def remember(self, sigs: dict[str, str]) -> None:
        """Keeps the last request of every brand, to notice changed filters after a restart."""
        data = self._load()
        data["sigs"] = {**data["sigs"], **sigs}
        self._save(data)

    def spend(self, now: float | None = None, turn: int | None = None) -> None:
        """Counts a request before it is sent. BudgetSpent if the limit is reached, SourceError if it cannot be saved."""
        now = time.time() if now is None else now
        today = datetime.fromtimestamp(now, timezone.utc).date()
        data = self._load()
        days = self._window(data["days"], today)
        if sum(days.values()) >= self.limit:
            raise BudgetSpent(f"mobile.de: the limit of {self.limit} requests in {WINDOW_DAYS} days is reached")
        days[today.isoformat()] = days.get(today.isoformat(), 0) + 1
        self._save({**data, "days": days, "last": now, "turn": data["turn"] if turn is None else turn})


class BudgetSpent(SourceError):
    """The limit is reached, wait until the oldest days leave the window."""


class SessionGone(SourceError):
    """The MCP session has expired, open a new one."""


class Lock:
    """One mobile.de poller per database: a second copy of the program does not spend requests."""

    def __init__(self, path: Path):
        self.path = path
        self.handle = None

    def take(self) -> bool:
        try:
            handle = open(self.path, "a+")
        except OSError:
            return False
        try:
            try:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except ImportError:  # Windows
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            handle.close()
            return False
        self.handle = handle
        return True


# ---------- page parser ----------

def flight_of(html: str) -> str:
    """Next.js data that the page passes in pieces through self.__next_f.push."""
    parts = []
    for chunk in PUSH.findall(html):
        try:
            parts.append(json.loads(chunk))
        except ValueError:
            continue
    return "".join(parts)


def _listings(flight: str) -> list[dict]:
    dec = json.JSONDecoder()
    for m in re.finditer(r'"listings":\[', flight):
        try:
            items, _ = dec.raw_decode(flight, m.end() - 1)
        except ValueError:
            continue
        if isinstance(items, list) and items and isinstance(items[0], dict) and "id" in items[0]:
            return items
    if re.search(r'"numResultsTotal":0\b', flight):
        return []  # nothing is on sale, that is not an error
    raise SourceError("mobile.de: no listings on the page")


def _string(segment: str, name: str) -> str:
    m = re.search(r'"' + name + r'":"((?:[^"\\]|\\.)*)"', segment)
    if not m:
        return ""
    try:
        return json.loads(f'"{m.group(1)}"').strip()
    except ValueError:
        return m.group(1).strip()


def _rows(flight: str) -> dict[str, str]:
    """Rows "<hex>:<json>" of the stream. Parts of a card (the time of posting, for example) are linked as "$L<hex>"."""
    out = {}
    for m in re.finditer(r'(?:^|\n)([0-9a-f]+):', flight):
        if m.group(1) not in out:
            end = flight.find("\n", m.end())
            out[m.group(1)] = flight[m.end():end if end >= 0 else len(flight)]
    return out


def _cards(flight: str) -> dict[str, str]:
    """Listing id -> its card (title, photos, time of posting) and the rows it links to, without other listings."""
    rows = _rows(flight)
    marks = [(m.start(), m.group(1)) for m in re.finditer(r'"listingId":(\d+),', flight)]
    out = {}
    for i, (pos, lid) in enumerate(marks):
        if lid in out and len(out[lid]) >= 200:
            continue
        line_end = flight.find("\n", pos)
        end = min(marks[i + 1][0] if i + 1 < len(marks) else len(flight),
                  line_end if line_end >= 0 else len(flight), pos + 20000)
        segment = flight[pos:end]
        refs = []
        for ref in dict.fromkeys(re.findall(r'"\$L([0-9a-f]+)"', segment)):
            row = rows.get(ref, "")
            if row and not row.startswith("I[") and all(x == lid for x in re.findall(r'"listingId":(\d+)', row)):
                refs.append(row[:8000])
        out[lid] = "\n".join([segment] + refs)
    return out


def berlin(dt: datetime) -> int:
    """German local time -> unix. Summer time lasts from the last Sunday of March to the last Sunday of October."""
    def last_sunday(year, month):
        d = date(year, month, 31)
        return d - timedelta(days=(d.weekday() + 1) % 7)
    start = datetime.combine(last_sunday(dt.year, 3), datetime.min.time()).replace(hour=2)
    end = datetime.combine(last_sunday(dt.year, 10), datetime.min.time()).replace(hour=3)
    offset = 2 if start <= dt < end else 1
    return int(dt.replace(tzinfo=timezone(timedelta(hours=offset))).timestamp())


def _number(value) -> int | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(round(value))
    digits = re.sub(r"\D", "", str(value or "").split(",")[0])
    return int(digits) if digits else None


def parse_page(html: str, info: dict | None = None) -> list[Car]:
    """Listings of the page, newest first. info gets the time of the oldest listing that is not an ad: it shows whether
    there were more new listings than fit on the page."""
    flight = flight_of(html)
    if not flight:
        raise SourceError("mobile.de: no data on the page (a check or a new layout)")
    cards = _cards(flight)
    out, seen, regular = [], set(), []
    for item in _listings(flight):
        lid = str(item.get("id") or "")
        make = ((item.get("make") or {}).get("localized") or "").strip()
        slug = BY_NAME.get(make.lower())
        if not lid.isdigit() or not slug or lid in seen:
            continue
        seen.add(lid)
        model = ((item.get("model") or {}).get("localized") or "").strip()
        if model.lower() in NOT_MODEL:
            model = ""
        attr = item.get("attr") or {}
        card = cards.get(lid, "")
        when = WHEN.search(card)
        created = 0
        if when:
            d, mo, y, h, mi = map(int, when.groups())
            try:
                created = berlin(datetime(y, mo, d, h, mi))
            except ValueError:
                created = 0
        if created and item.get("type") not in SPONSORED and '"isSponsored":true' not in card:
            regular.append(created)
        first = re.search(r"(\d{4})", str(attr.get("fr") or ""))
        year = int(first.group(1)) if first else (
            datetime.now(timezone.utc).year if item.get("isConditionNew") else None)  # a new car has no registration date
        price = _number((((item.get("price") or {}).get("grs") or {}).get("amount")))
        dealer = (item.get("contact") or {}).get("enumType") == "DEALER"
        country = str(attr.get("cn") or "").upper()
        place = ", ".join(filter(None, (str(attr.get("loc") or "").strip(), country if country and country != "DE" else "")))
        own = re.search(r'"testId":"([a-z]+-result-listing-\d+)-image', card)
        photos = list(dict.fromkeys(re.findall(
            r'"src":"(img\.classistatic\.de/[^"?]+)","testId":"' + re.escape(own.group(1)) + '-image', card))) if own else []
        sub = _string(card, "subTitle")
        title = _string(card, "title") or " ".join(filter(None, (MAKES[slug].name, model)))
        out.append(Car(id=lid, title=title, make=MAKES[slug].name, model=model,
                       price=price if price and price > 1 else None, year=year, km=_number(attr.get("ml")),
                       specs=sub if re.search(r"\w", sub) else "", seller="dealer" if dealer else "private",
                       seller_type="DL" if dealer else "OW", location=place, url=DETAIL.format(lid),
                       photos=[PHOTO.format(p) for p in photos][:10], created_at=created,
                       brand_slug=slug, site="mobilede", currency="EUR"))
    if info is not None:
        info["oldest"] = min(regular) if regular else 0
        info["regular"] = len(regular)
    return sorted(out, key=lambda c: c.created_at or 0, reverse=True)


# ---------- Bright Data MCP ----------

def _payload(response: httpx.Response) -> dict:
    if "text/event-stream" in response.headers.get("content-type", ""):
        events = [line[5:].strip() for line in response.text.splitlines() if line.startswith("data:")]
        for raw in reversed(events):
            try:
                return json.loads(raw)
            except ValueError:
                continue
        raise SourceError("Bright Data: empty answer")
    try:
        return response.json()
    except ValueError as exc:
        raise SourceError("Bright Data: the answer is not JSON") from exc


def unwrap(text: str) -> dict:
    """web_fetch wraps its answer in UNTRUSTED...BEGIN/END marks, inside is JSON with content and next."""
    begin = re.search(r"=====UNTRUSTED_([0-9a-f]+)_BEGIN=====", text)
    if not begin:
        raise SourceError("Bright Data: " + " ".join(text.split())[:200])
    end = text.rfind(f"=====UNTRUSTED_{begin.group(1)}_END=====")
    body = text[begin.end():end if end > begin.end() else len(text)]
    try:
        data = json.loads(body.strip())
    except ValueError as exc:
        raise SourceError("Bright Data: cannot read the answer of web_fetch") from exc
    if not isinstance(data, dict):
        raise SourceError("Bright Data: cannot read the answer of web_fetch")
    return data


class MobileDe(Source):
    key = "mobilede"
    parallel = 1
    scope = 1
    paid = True

    def __init__(self, proxy: str | None = None, key: str | None = None, every_sec: float | None = None):
        super().__init__(proxy)
        self.token = (key if key is not None else os.getenv("BRIGHTDATA_API_KEY", "")).strip()
        self.every = max(float(MIN_EVERY), every_sec if every_sec else every())
        self.budget = Budget(min(MAX_LIMIT, int(WINDOW_DAYS * 86400 // self.every)))
        self.session: str | None = None
        self.calls = 0
        self.period = 1  # a brand is requested again after this many requests, see stale_after
        self.lane_at: dict[tuple, float] = {}
        self.models: dict = {}  # brand -> chosen models (None means all), see tune()
        self.price_aed: int | None = None  # lowest price from the settings, in dirhams
        self.catalog = None
        self.requery: set[str] = set()  # brands whose request has changed: their next pass is silent
        self.lock: Lock | None = None
        self.locked_out = False
        self.warned: dict[str, str] = {}

    @property
    def interval(self) -> float:
        """Pause between requests."""
        return self.every

    @property
    def stale_after(self) -> float:
        """A brand counts as forgotten only if it was not requested three times longer than usual."""
        return max(STALE_MIN, 3 * self.period * self.interval)

    def tune(self, wants: dict, catalog=None) -> None:
        """What the settings ask for: {"models": {brand: models | None}, "price_min": AED | None}."""
        self.models = dict(wants.get("models") or {})
        self.price_aed = wants.get("price_min")
        self.catalog = catalog

    def price_eur(self) -> int | None:
        rates = getattr(self.catalog, "rates", None) or {}
        per_eur = rates.get("EUR")
        if not self.price_aed or not per_eur:
            return None
        return int(self.price_aed / per_eur * PRICE_MARGIN) or None

    def bind(self, store) -> None:
        self.budget.store = store
        try:
            file = store.db.execute("PRAGMA database_list").fetchone()[2]
        except Exception:
            file = ""
        if file:
            self.lock = Lock(Path(file).with_name("mobilede.lock"))
            self.locked_out = not self.lock.take()
            if self.locked_out:
                log.warning("mobile.de: another copy of the program already uses this database, no requests from here")

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=CALL_TIMEOUT, proxy=self.proxy or None,
                                 headers={"Authorization": f"Bearer {self.token}",
                                          "Accept": "application/json, text/event-stream",
                                          "Content-Type": "application/json"})

    def _warn_once(self, kind: str, text: str) -> None:
        day = datetime.now(timezone.utc).date().isoformat()
        if self.warned.get(kind) != day:
            self.warned[kind] = day
            log.warning(text)

    async def _rpc(self, method: str, params: dict | None = None, note: bool = False) -> dict:
        self.calls += 1
        body = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        if not note:
            body["id"] = self.calls
        headers = {"Mcp-Session-Id": self.session} if self.session else {}
        try:
            response = await self.http.post(MCP_URL, json=body, headers=headers)
        except httpx.HTTPError as exc:  # no address or headers here: they contain the key
            raise SourceError(f"Bright Data: {type(exc).__name__}") from None
        if note:
            return {}
        if response.status_code != 200:
            gone = response.status_code == 404 and self.session
            self.session = None  # after any error the next request opens a new session
            if gone:
                raise SessionGone("Bright Data: the MCP session is closed")
            if response.status_code in (401, 403):
                raise SourceError(f"Bright Data: HTTP {response.status_code} (BRIGHTDATA_API_KEY was not accepted)")
            raise SourceError(f"Bright Data: HTTP {response.status_code}")
        data = _payload(response)
        if method == "initialize":
            self.session = response.headers.get("mcp-session-id") or None
        if "error" in data:
            raise SourceError("Bright Data: " + str((data.get("error") or {}).get("message") or data["error"])[:200])
        return data.get("result") or {}

    async def _connect(self) -> None:
        if self.session is not None:
            return
        await self._rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                       "clientInfo": {"name": "car-parser", "version": "1.0"}})
        await self._rpc("notifications/initialized", note=True)

    async def _fetch(self, args: dict) -> dict:
        for attempt in range(2):
            await self._connect()
            try:
                result = await self._rpc("tools/call", {"name": "web_fetch", "arguments": args})
            except SessionGone:
                if attempt:
                    raise
                continue
            text = "".join(c.get("text", "") for c in result.get("content") or [] if isinstance(c, dict))
            if result.get("isError"):
                raise SourceError("Bright Data: " + " ".join(text.split())[:200])
            return unwrap(text)
        raise SourceError("Bright Data: cannot open an MCP session")

    async def ready(self) -> None:
        """Waits before the brands are chosen: Germany may be switched off in the app meanwhile."""
        try:
            wait = self.budget.last() + self.interval - time.time()
        except SourceError:
            return  # no counter, page() will refuse by itself
        if wait > 0:
            await asyncio.sleep(min(wait, self.interval))

    async def page(self, url: str, turn: int | None = None) -> str:
        """The whole page: the first part is a counted request, the rest is read by snapshot_id."""
        if not self.token:
            raise SourceError("mobile.de: BRIGHTDATA_API_KEY is empty")
        await self.start()
        await self.ready()
        self.budget.spend(turn=turn)  # before the request: a failed one counts too
        args = {"url": url, "format": "html", "country": "de"}
        parts, start, snapshot = [], 0, None
        for _ in range(MAX_CHUNKS):
            data = await self._fetch(args)
            parts.append(str(data.get("content") or ""))
            nxt = data.get("next")
            if not isinstance(nxt, dict) or not nxt.get("snapshot_id"):
                break
            try:
                step = int(nxt.get("start") or 0)
            except (TypeError, ValueError):
                step = 0
            if step <= start or (snapshot and str(nxt["snapshot_id"]) != snapshot):
                raise SourceError("Bright Data: reading the page does not advance")
            start, snapshot = step, str(nxt["snapshot_id"])
            args = {"url": url, "format": "html", "country": "de", "snapshot_id": snapshot, "start": start}
        else:
            log.warning("mobile.de: the page is longer than %d parts, using what was read", MAX_CHUNKS)
        return "".join(parts)

    async def poll(self, brands: list[str]) -> dict[str, list[Car] | Exception]:
        if self.locked_out:
            self._warn_once("lock", "mobile.de: another copy of the program uses this database, skipping")
            return {}
        main, flood, sig = plan(brands, self.models, self.catalog)
        if not main and not flood:
            return {}
        price = self.price_eur()
        self.period = max(-(-3 * len(main) // 2) if flood else len(main), 3 * len(flood) if main else len(flood), 1)
        try:
            turn, known = self.budget.turn(), self.budget.sigs()
        except SourceError as exc:
            lane = (main or flood)[0]
            return {b: exc for b in lane.brands}
        lane = pick(main, flood, turn)
        info: dict = {}
        try:
            cars = parse_page(await self.page(search_url(lane, price), turn=turn + 1), info)
        except BudgetSpent as exc:
            self._warn_once("budget", f"{exc}, waiting until the oldest days leave the window")
            return {}
        except Exception as exc:
            return {b: exc for b in lane.brands}
        now = {b: f"{sig[b]}|{price or ''}" for b in lane.brands}
        # Other models or another price in the settings: old listings may show up, so this pass is silent.
        self.requery = {b for b in lane.brands if b in known and known[b] != now[b]}
        try:
            self.budget.remember(now)
        except SourceError as exc:
            log.warning("%s", exc)
        previous, self.lane_at[lane] = self.lane_at.get(lane), time.time()
        if previous and info.get("regular", 0) >= 10 and info.get("oldest", 0) > previous:
            log.info("mobile.de %s: more new listings than fit on the page, some were missed",
                     ", ".join(lane.brands))
        result: dict[str, list[Car] | Exception] = {b: [] for b in lane.brands}
        for car in cars:
            if car.brand_slug in result:
                result[car.brand_slug].append(car)
        return result
