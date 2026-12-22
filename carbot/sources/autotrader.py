"""AutoTrader.ca: one search for all brands, newest first."""
import json
import logging
import re
from datetime import datetime
from urllib.parse import urljoin, urlsplit

from carbot.brands import MAKES
from carbot.parser import Car
from carbot.sources import Source, SourceError

BASE = "https://www.autotrader.ca"
PAGE_SIZE = 50
IDS = {m.slug: m.autotrader for m in MAKES.values() if m.autotrader}  # brand -> id of the make (mmmv)
# vehicle.make -> brand
BY_NAME = {n.lower(): m.slug for m in MAKES.values() if m.autotrader for n in (m.name, *m.names)}
NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
log = logging.getLogger(__name__)


def build_id(html: str) -> str:
    try:
        value = json.loads(NEXT.search(html).group(1))["buildId"]
        if not isinstance(value, str) or not value:
            raise ValueError("empty buildId")
        return value
    except (AttributeError, KeyError, ValueError, TypeError) as exc:
        raise SourceError("AutoTrader: missing buildId") from exc


def number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    match = re.search(r'\d[\d,]*', str(value or ""))
    return int(match.group().replace(",", "")) if match else None


def parse_list(data: dict) -> list[Car]:
    try:
        listings = data["pageProps"]["listings"]
        if not isinstance(listings, list):
            raise TypeError("listings")
    except (KeyError, TypeError) as exc:
        raise SourceError("AutoTrader: missing listings") from exc
    out = []
    for item in listings:
        tracking = {p.get("key"): p.get("value") for p in item.get("trackingParameters", []) if isinstance(p, dict)}
        if tracking.get("relevance_adjustment") == "sponsored":
            continue
        vehicle = item.get("vehicle") or {}
        slug = BY_NAME.get(str(vehicle.get("make", "")).lower())
        if not slug or not item.get("id"):
            continue
        location = item.get("location") or {}
        private = (item.get("seller") or {}).get("type") == "PrivateSeller"
        price = number((item.get("price") or {}).get("priceRaw"))
        out.append(Car(id=str(item["id"]), title=item.get("title") or "", make=MAKES[slug].name,
                       model=vehicle.get("model") or "", price=price if price and price > 1 else None,
                       year=number(vehicle.get("modelYear")),
                       km=number(tracking.get("mileage")) if tracking.get("mileage") is not None else number(vehicle.get("mileageInKm")),
                       specs=vehicle.get("modelVersionInput") or "", seller="private" if private else "dealer",
                       seller_type="OW" if private else "DL", location=", ".join(filter(None, (location.get("city"), location.get("provinceCode")))),
                       url=urljoin(BASE, item.get("url") or ""),
                       photos=[urljoin(BASE, p.replace("/250x188.webp", "/1280x960.webp")) for p in (item.get("images") or []) if isinstance(p, str)][:10],
                       brand_slug=slug, site="autotrader", currency="CAD"))
    return out


def parse_detail(data: dict) -> int:
    try:
        value = data["pageProps"]["listingDetails"]["createdTimestampWithOffset"]
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise SourceError("AutoTrader: missing created timestamp") from exc


class AutoTrader(Source):
    key = "autotrader"
    interval = 20.0

    def __init__(self, proxy: str | None = None):
        super().__init__(proxy)
        self.build = None
        self.warned = set()

    async def _build(self):
        response = await self.http.get(BASE + "/cars", params={"sort": "age", "desc": "1"})
        if response.status_code != 200:
            raise SourceError(f"AutoTrader: HTTP {response.status_code}")
        self.build = build_id(response.text)

    async def _data(self, path, params):
        if not self.build:
            await self._build()
        for attempt in range(2):
            response = await self.http.get(f"{BASE}/_next/data/{self.build}/{path}", params=params,
                                           headers={"x-nextjs-data": "1"})
            if response.status_code == 404 and not attempt:
                await self._build()
                continue
            if response.status_code != 200:
                raise SourceError(f"AutoTrader: HTTP {response.status_code}")
            try:
                return response.json()
            except ValueError as exc:
                raise SourceError("AutoTrader: invalid JSON") from exc

    async def poll(self, brands: list[str]) -> dict[str, list[Car] | Exception]:
        supported = list(dict.fromkeys(b for b in brands if b in IDS))
        for brand in set(brands) - IDS.keys() - self.warned:
            log.warning("AutoTrader: %s is not supported here, skipping it", brand)
            self.warned.add(brand)
        if not supported:
            return {}
        try:
            await self.start()
            data = await self._data("lst.json", {"sort": "age", "desc": "1", "size": str(PAGE_SIZE),
                                                    "mmmv": ",".join(f"{IDS[b]}|||" for b in supported)})
            result = {b: [] for b in supported}
            for car in parse_list(data):
                if car.brand_slug in result:
                    result[car.brand_slug].append(car)
            return result
        except Exception as exc:
            return {b: exc for b in supported}

    async def enrich(self, car: Car) -> Car:
        try:
            await self.start()
            slug = urlsplit(car.url).path.rstrip("/").rsplit("/", 1)[-1]
            car.created_at = parse_detail(await self._data(f"details/{slug}.json", {"slug": slug}))
        except Exception:
            pass
        return car
