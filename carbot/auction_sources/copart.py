"""Copart (USA): the nearest sales of every brand, up to 100 lots each.

Uses the same JSON as the search page of the site: POST /public/lots/search-results. If the site answers with a check
for robots, the pass stops with an error.

Only yards in the USA are taken. Mileage comes in miles and is converted to km."""
import asyncio
import json
import logging
import time

from carbot.auction_sources import WallError, miles_to_km, nice, place, whole
from carbot.auctions import AuctionSource, Lot
from carbot.brands import MAKES
from carbot.sources import SourceError

BASE = "https://www.copart.com"
SEARCH = BASE + "/public/lots/search-results"
PAGE = 100  # lots per brand, the most the site gives at once
PAUSE = 1.0  # seconds between brands

# Our brand -> how Copart spells it (lot_make_desc)
MAKE_NAMES: dict[str, tuple[str, ...]] = {
    "ferrari": ("FERRARI",),
    "rolls-royce": ("ROLLS-ROYCE",),
    "bugatti": ("BUGATTI",),
    "koenigsegg": ("KOENIGSEGG",),
    "porsche": ("PORSCHE",),
    "mercedes-benz": ("MERCEDES-BENZ",),
    "lamborghini": ("LAMBORGHINI",),
    "bentley": ("BENTLEY",),
    "mclaren": ("MCLAREN AUTOMOTIVE", "MCLAREN"),
    "aston-martin": ("ASTON MARTIN",),
    "pagani": ("PAGANI",),
    "maserati": ("MASERATI",),
    "maybach": ("MAYBACH",),
    "bmw": ("BMW",),
    "audi": ("AUDI",),
    "land-rover": ("LAND ROVER",),
    "lexus": ("LEXUS",),
    "genesis": ("GENESIS",),
    "cadillac": ("CADILLAC",),
    "lincoln": ("LINCOLN",),
    "infiniti": ("INFINITI",),
    "jaguar": ("JAGUAR",),
    "alfa-romeo": ("ALFA ROMEO",),
    "lotus": ("LOTUS",),
    "tesla": ("TESLA",),
    "volvo": ("VOLVO",),
    "polestar": ("POLESTAR",),
    "lucid": ("LUCID MOTORS", "LUCID"),
    "acura": ("ACURA",),
}

log = logging.getLogger(__name__)


def query(names: tuple[str, ...]) -> dict:
    """Body of the search request, the same as the page sends: the brand, cars only, the nearest sales first."""
    return {
        "query": ["*"],
        "filter": {"MAKE": [f'lot_make_desc:"{n}"' for n in names], "VEHT": ["vehicle_type_code:VEHTYPE_V"]},
        "sort": ["auction_date_type desc", "auction_date_utc asc"],
        "page": 0, "size": PAGE, "start": 0,
        "watchListOnly": False, "freeFormSearch": False, "hideImages": False, "defaultSort": False,
        "specificRowProvided": False, "displayName": "", "searchName": "", "backUrl": "",
        "includeTagByField": {}, "rawParams": {},
    }


def location(item: dict) -> str:
    """"NY - NEWBURGH" -> "Newburgh, NY"."""
    yard = str(item.get("yn") or "").strip()
    state, sep, city = yard.partition(" - ")
    if sep and city:
        return f"{place(city)}, {state.strip()}"
    city, state = place(str(item.get("locCity") or "")), str(item.get("locState") or "").strip()
    return ", ".join(filter(None, (city, state))) or place(yard)


def photo(item: dict) -> str:
    """Thumbnail from the search, the app shows small photos."""
    url = str(item.get("tims") or "").strip()
    return url if url.startswith(("https://", "http://")) else ""


def parse(data: dict, slug: str, now: float | None = None) -> list[Lot]:
    """Answer of the search -> lots with a sale ahead or without a date yet."""
    try:
        if data.get("returnCode") not in (None, 1):
            raise ValueError(data.get("returnCodeDesc") or data.get("returnCode"))
        items = data["data"]["results"]["content"]
        if not isinstance(items, list):
            raise TypeError("content")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise SourceError(f"Copart: no lots in the answer ({exc})") from exc
    now = time.time() if now is None else now
    make = MAKES[slug].name
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        lot_id = str(item.get("ln") or item.get("lotNumberStr") or "").strip()
        if not lot_id or (item.get("locCountry") or "USA") != "USA":
            continue
        dynamic = item.get("dynamicLotDetails") or {}
        if dynamic.get("lotSold"):
            continue
        sale_at = int((whole(item.get("ad")) or 0) / 1000)
        if sale_at and sale_at <= now:
            continue
        model = nice(str(item.get("lm") or ""))
        full = str(item.get("lmtd") or "").strip() or " ".join(
            filter(None, (str(item.get("lm") or "").strip(), str(item.get("ltd") or "").strip())))
        year = whole(item.get("lcy"))
        slug_url = str(item.get("ldu") or "").strip().strip("/")
        out.append(Lot(
            source="copart", lot_id=lot_id, brand_slug=slug,
            title=" ".join(filter(None, (str(year or ""), make, nice(full)))),
            make=make, model=model, year=year, km=miles_to_km(item.get("orr")),
            bid=whole(dynamic.get("currentBid")) or whole(item.get("hb")), buy_now=whole(item.get("bnp")),
            currency=str(item.get("cuc") or "USD").strip() or "USD", sale_at=sale_at,
            location=location(item), damage=place(str(item.get("dd") or "")), photo=photo(item),
            url=f"{BASE}/lot/{lot_id}/{slug_url}" if slug_url else f"{BASE}/lot/{lot_id}",
        ))
    return out


class Copart(AuctionSource):
    key = "copart"
    name = "Copart"
    interval = 900.0
    pause = PAUSE
    clock = staticmethod(time.time)  # replaced in tests

    async def brand(self, slug: str) -> list[Lot]:
        r = await self.http.post(SEARCH, json=query(MAKE_NAMES[slug]),
                                 headers={"Accept": "application/json, text/plain, */*"})
        text = r.text
        if "_Incapsula_Resource" in text and "returnCode" not in text:
            raise WallError(f"Copart: a check for robots instead of lots (HTTP {r.status_code})")
        if r.status_code != 200:
            raise SourceError(f"Copart: HTTP {r.status_code}")
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise SourceError("Copart: the answer is not JSON") from exc
        return parse(data, slug, self.clock())

    async def poll(self, brands: list[str]) -> list[Lot]:
        """Brands one by one. A failed brand does not stop the others. If all of them failed or the site shows a check
        for robots, the pass ends with an error."""
        await self.start()
        wanted = [b for b in dict.fromkeys(brands) if b in MAKE_NAMES and b in MAKES]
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
                log.warning("Copart %s: %s", slug, e)
        if errors and len(errors) == len(wanted):
            raise errors[0]
        return out
