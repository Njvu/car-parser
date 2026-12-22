"""IAAI (USA): the page https://www.iaai.com/Vehiclelisting/<brand>, first 100 lots with the nearest sales on top.

The site may answer with a check for robots, it depends on your internet address. Then the pass stops with an error and
the next one comes later.

There is no current bid on the page, only the "Buy Now" price if the lot has one. The time of the sale is given in US
Central time, mileage in miles, both are converted."""
import asyncio
import html
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from carbot.auction_sources import WallError, miles_to_km, nice, whole
from carbot.auctions import AuctionSource, Lot
from carbot.brands import MAKES
from carbot.sources import SourceError

BASE = "https://www.iaai.com"
PAUSE = 3.0  # seconds between brands, the pages are heavy

# Our brand -> name in the address /Vehiclelisting/<name>
MAKE_PATHS: dict[str, str] = {
    "ferrari": "Ferrari", "rolls-royce": "Rolls-Royce", "bugatti": "Bugatti", "koenigsegg": "Koenigsegg",
    "porsche": "Porsche", "mercedes-benz": "Mercedes-Benz", "lamborghini": "Lamborghini", "bentley": "Bentley",
    "mclaren": "McLaren", "aston-martin": "Aston Martin", "pagani": "Pagani", "maserati": "Maserati",
    "maybach": "Maybach", "bmw": "BMW", "audi": "Audi", "land-rover": "Land Rover", "lexus": "Lexus",
    "genesis": "Genesis", "cadillac": "Cadillac", "lincoln": "Lincoln", "infiniti": "Infiniti", "jaguar": "Jaguar",
    "alfa-romeo": "Alfa Romeo", "lotus": "Lotus", "tesla": "Tesla", "volvo": "Volvo", "polestar": "Polestar",
    "lucid": "Lucid", "acura": "Acura",
}
# Time zones the site uses for sales, usually CST or CDT
ZONES = {"EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "MST": -7, "MDT": -6, "PST": -8, "PDT": -7,
         "AKST": -9, "AKDT": -8, "HST": -10, "UTC": 0, "GMT": 0}
# The page of a brand has all kinds of vehicles, these are not cars
NOT_CARS = re.compile(r"motorcycle|boat|marine|jet ?ski|snowmobile|\batv|trailer|recreational|\brv\b|\bbus|"
                      r"heavy|industrial|equipment|powersport|lawn|golf", re.I)
ROW = '<div class="table-row table-row-border">'
MONTHS = {m: i for i, m in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
                                      "Dec"), 1)}

log = logging.getLogger(__name__)


def listing_url(slug: str) -> str:
    return f"{BASE}/Vehiclelisting/{quote(MAKE_PATHS[slug])}"


def text_of(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))).strip()


def field(block: str, label: str) -> str:
    """Value from a hint like title="Primary Damage: Rear"."""
    m = re.search(r'title="' + re.escape(label) + r':\s*([^"]*)"', block)
    return html.unescape(m.group(1)).strip() if m else ""


def hours24(hour: int, minute: int, ampm: str) -> tuple[int, int]:
    hour %= 12
    return (hour + 12 if ampm.lower() == "pm" else hour), minute


def sale_time(block: str, now: float) -> int:
    """Unix time of the sale, 0 if there is no date yet.

    The date with the year is in the watch list button ("12/21/2026 8:30:00 AM +00:00"). Despite +00:00 it is in the
    time zone shown next to it ("Mon Dec 21, 8:30am CST")."""
    shown = re.search(r'data-list__value--action">([^<]*)<', block)
    shown = html.unescape(shown.group(1)).strip() if shown else ""
    zone = re.search(r"\b([A-Z]{3,4})\s*$", shown)
    offset = timezone(timedelta(hours=ZONES.get(zone.group(1) if zone else "", -6)))
    watch = re.search(r"AddDelWatch\(this,\s*'[^']*',\s*'[^']*',\s*'([^']*)'", block)
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d{1,2}):(\d{2})(?::\d{2})?\s*([AP]M)",
                  html.unescape(watch.group(1)) if watch else "", re.I)
    if m:
        month, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hour, minute = hours24(int(m.group(4)), int(m.group(5)), m.group(6))
        return int(datetime(year, month, day, hour, minute, tzinfo=offset).timestamp())
    m = re.search(r"([A-Z][a-z]{2}) (\d{1,2}), (\d{1,2})(?::(\d{2}))?\s*([ap]m)", shown)
    if not m or m.group(1) not in MONTHS:
        return 0
    hour, minute = hours24(int(m.group(3)), int(m.group(4) or 0), m.group(5))
    year = datetime.fromtimestamp(now, offset).year
    when = datetime(year, MONTHS[m.group(1)], int(m.group(2)), hour, minute, tzinfo=offset)
    if when.timestamp() < now - 180 * 86400:  # "Jan 4" seen in December is next year
        when = when.replace(year=year + 1)
    return int(when.timestamp())


def odometer(block: str) -> int | None:
    """"42,983 mi (Not Required/Exempt)" -> km. "1 mi (Inoperable Digital Dash)" means unknown."""
    m = re.match(r"([\d,]+)\s*(mi|km)\b(.*)", field(block, "Odometer"), re.I)
    if not m or re.search(r"inoperable", m.group(3), re.I):
        return None
    value = whole(m.group(1))
    if not value or value <= 1:
        return None
    return value if m.group(2).lower() == "km" else miles_to_km(value)


def location(block: str) -> str:
    """Where the car is: "Santa Clarita, CA" or the yard, "West Palm Beach, Florida"."""
    where = field(block, "Vehicle Location")
    if where:
        return where
    m = re.search(r'aria-label="Branch Name">([^<]*)<', block)
    branch = text_of(m.group(1)) if m else field(block, "Branch")
    return re.sub(r"\s*\(([^)]*)\)\s*$", r", \1", branch)


def parse(page: str, slug: str, now: float | None = None) -> list[Lot]:
    """Page of a brand -> lots in the USA with a sale ahead or without a date yet."""
    if 'data-resultcount="' not in page:
        if "_Incapsula_Resource" in page:
            raise WallError("IAAI: a check for robots instead of the page")
        raise SourceError("IAAI: no lots on the page")
    now = time.time() if now is None else now
    make = MAKES[slug].name
    out, seen = [], set()
    for block in page.split(ROW)[1:]:
        head = re.search(r'<h4[^>]*>\s*<a href="/VehicleDetail/(\d+)~([A-Za-z]+)"[^>]*>([^<]*)</a>', block)
        if not head or head.group(1) in seen:
            continue
        lot_id, market, heading = head.group(1), head.group(2), text_of(head.group(3))
        if market.upper() != "US" or NOT_CARS.search(field(block, "Vehicle Type")):
            continue
        sale_at = sale_time(block, now)
        if sale_at and sale_at <= now:
            continue
        # ImageModalClicked('stock', 'id~US', 'VIN', 'yard', 'year', 'MAKE', 'MODEL', 'TRIM', ...)
        args = re.search(r"ImageModalClicked\(" + r",\s*".join([r"'([^']*)'"] * 8), block)
        if args:
            year = whole(args.group(5))
            model = html.unescape(args.group(7)).strip()
            full = " ".join(filter(None, (model, html.unescape(args.group(8)).strip())))
        else:  # "2007 PORSCHE 911 CARRERA 4S": the year, then the make and the model
            first, _, rest = heading.partition(" ")
            year = whole(first) if first.isdigit() else None
            full = rest.split(" ", 1)[1] if year and " " in rest else heading
            model = full.split(" ", 1)[0]
        photo = re.search(r'data-src="(https://vis\.iaai\.com/[^"]+)"', block)
        buy_now = re.search(r"Buy Now\s*\$([\d,]+)(?:\s*([A-Z]{3}))?", text_of(block.partition("<!--Status Col-->")[2]))
        seen.add(lot_id)
        out.append(Lot(
            source="iaai", lot_id=lot_id, brand_slug=slug,
            title=" ".join(filter(None, (str(year or ""), make, nice(full)))),
            make=make, model=nice(model), year=year, km=odometer(block),
            bid=None, buy_now=whole(buy_now.group(1)) if buy_now else None,
            currency=(buy_now.group(2) if buy_now and buy_now.group(2) else "USD"),
            sale_at=sale_at, location=location(block), damage=field(block, "Primary Damage"),
            photo=html.unescape(photo.group(1)) if photo else "",
            url=f"{BASE}/VehicleDetail/{lot_id}~{market}",
        ))
    return out


class IAAI(AuctionSource):
    key = "iaai"
    name = "IAAI"
    interval = 1800.0  # sales are set days ahead, no need to ask more often
    pause = PAUSE
    clock = staticmethod(time.time)  # replaced in tests

    async def brand(self, slug: str) -> list[Lot]:
        r = await self.http.get(listing_url(slug), headers={"Accept": "text/html,application/xhtml+xml"})
        if "_Incapsula_Resource" in r.text and 'data-resultcount="' not in r.text:
            raise WallError(f"IAAI: a check for robots instead of the page (HTTP {r.status_code})")
        if r.status_code != 200:
            raise SourceError(f"IAAI: HTTP {r.status_code}")
        return parse(r.text, slug, self.clock())

    async def poll(self, brands: list[str]) -> list[Lot]:
        """Brands one by one. A failed brand does not stop the others. If all of them failed or the site shows a check
        for robots, the pass ends with an error."""
        await self.start()
        wanted = [b for b in dict.fromkeys(brands) if b in MAKE_PATHS and b in MAKES]
        out: list[Lot] = []
        errors: list[Exception] = []
        for i, slug in enumerate(wanted):
            if i and self.pause:
                await asyncio.sleep(self.pause)
            try:
                out += await self.brand(slug)
            except asyncio.CancelledError:
                raise
            except WallError:
                raise
            except Exception as e:
                errors.append(e)
                log.warning("IAAI %s: %s", slug, e)
        if errors and len(errors) == len(wanted):
            raise errors[0]
        return out
