"""Auctions. Lots are shown on the "Auctions" tab of the app, they are not sent anywhere.

A lot is shown while the site has it: until the sale if the site tells the time of the sale, otherwise as long as the
lot is still listed (not seen for GONE_AFTER means the site has removed it).

Lot is what we know about a lot, AuctionSource is what an auction has to implement. The auctions themselves are in
carbot/auction_sources/<key>.py and are listed in AUCTION_SOURCES."""
import math
import re
from dataclasses import asdict, dataclass
from importlib import import_module

import httpx

from carbot.sources import BROWSER_UA, TIMEOUT

LIVE_WINDOW = 3 * 3600  # a sale takes a few hours, the lot stays visible for this long after the start
ENDED_GRACE = 3600  # the lot is deleted this long after it was hidden
GONE_AFTER = 3 * 3600  # a lot without a sale date disappears if it was not listed for this long
MAX_AGE = 60 * 24 * 3600  # no lot is kept longer than this


@dataclass
class Lot:
    source: str  # key of the auction: copart, iaai
    lot_id: str
    brand_slug: str  # our brand, see carbot/brands.py
    title: str
    make: str = ""
    model: str = ""
    year: int | None = None
    km: int | None = None  # always kilometres
    bid: int | None = None  # current bid
    buy_now: int | None = None
    currency: str = "USD"
    sale_at: int = 0  # unix time of the sale, 0 if unknown
    location: str = ""
    damage: str = ""
    photo: str = ""
    url: str = ""  # page of the lot on the site

    def wire(self) -> dict:
        return asdict(self)


class AuctionSource:
    key = ""
    name = ""
    interval = 900.0  # seconds between passes

    def __init__(self, proxy: str | None = None):
        self.proxy = proxy
        self.http: httpx.AsyncClient | None = None

    async def start(self) -> None:
        if self.http is None:
            self.http = httpx.AsyncClient(timeout=TIMEOUT, proxy=self.proxy or None, follow_redirects=True,
                                          headers={"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"})

    async def close(self) -> None:
        http, self.http = self.http, None
        if http:
            await http.aclose()

    async def poll(self, brands: list[str]) -> list[Lot]:
        """Active lots of these brands (slugs from carbot/brands.py)."""
        raise NotImplementedError


# Key -> (module, class)
AUCTION_SOURCES: dict[str, tuple[str, str]] = {
    "copart": ("carbot.auction_sources.copart", "Copart"),
    "iaai": ("carbot.auction_sources.iaai", "IAAI"),
}


def source_name(key: str) -> str:
    """Name of the auction, or the key if it cannot be loaded."""
    try:
        module, cls = AUCTION_SOURCES[key]
        return getattr(import_module(module), cls).name or key
    except Exception:
        return key


def sale_time(value) -> int:
    """Time of the sale -> unix seconds, 0 if unknown. Milliseconds are converted."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        return 0
    value = int(value)
    return value // 1000 if value > 100_000_000_000 else value


# ---------- where the car is and what is wrong with it ----------

US_STATES: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
STATE_BY_NAME = {name.lower(): code for code, name in US_STATES.items()}
STATE_AHEAD = re.compile("^([A-Za-z]{2})\\s*[-\u2013\u2014]\\s*\\S")  # "NY - NEWBURGH"
STATE_TAIL = re.compile(r"\s*\(([^)]*)\)\s*$")  # "West Palm Beach (Florida)"
ZIP_TAIL = re.compile(r"\s+\d{5}(?:-\d{4})?$")  # "Dallas, TX 75201"


def lot_state(location) -> str:
    """Two-letter code of the US state in the location of a lot, empty if there is none.

    Understands "NY - NEWBURGH", "Denver South, CO", "Englishtown, New Jersey", "West Palm Beach (Florida)" and an
    optional ZIP code at the end."""
    if not isinstance(location, str):
        return ""
    text = " ".join(location.split())
    ahead = STATE_AHEAD.match(text)
    if ahead and ahead.group(1).upper() in US_STATES:
        return ahead.group(1).upper()
    inner = STATE_TAIL.search(text)
    tail = inner.group(1) if inner else text.rpartition(",")[2]
    tail = ZIP_TAIL.sub("", tail.strip())
    if tail.upper() in US_STATES:
        return tail.upper()
    return STATE_BY_NAME.get(tail.lower(), "")


# Parts of the words that Copart and IAAI use for damage
SERIOUS_DAMAGE = ("burn", "fire", "flood", "water", "rollover", "roll over", "biohazard", "chemical", "all over",
                  "stripped", "frame", "structural")
LIGHT_DAMAGE = ("minor dent", "hail", "vandal")
CLEAN_DAMAGE = ("normal wear",)
NO_DAMAGE = ("", "none", "no damage")


def damage_kind(damage) -> str:
    """"serious" (fire, water, rollover, frame), "light" (dents, scratches, hail), "none" (normal wear or nothing
    stated) or "other" (hit from the front, from the side and so on)."""
    text = " ".join(damage.lower().split()) if isinstance(damage, str) else ""
    if any(word in text for word in SERIOUS_DAMAGE):
        return "serious"
    if text in NO_DAMAGE or any(word in text for word in CLEAN_DAMAGE):
        return "none"
    if any(word in text for word in LIGHT_DAMAGE):
        return "light"
    return "other"
