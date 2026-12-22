"""A car listing (Car) and the parser of dubizzle pages."""
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
LISTINGS_ACTION = "listings/fetchListingDataForQuery/fulfilled"
FILTERS_ACTION = "filters/definition/fulfilled"
CATEGORY_ROOT = "motors/used-cars"
SELLERS = {"OW": "owner", "DL": "dealer"}
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
SITE_SUFFIX = ".dubizzle.com"
INT_LIMIT = 10 ** 15
TEXT_FIELDS = ("title", "make", "model", "specs", "seller", "location", "url")


def whole_text(value: str) -> str:
    """Sites that cut long titles may leave half of an emoji. It cannot be saved or sent, so it becomes "?"."""
    return value.encode("utf-8", "replace").decode("utf-8")


@dataclass
class Car:
    id: int | str
    title: str
    make: str
    model: str
    price: int | None
    year: int | None
    km: int | None
    specs: str
    seller: str  # owner | dealer | private, or whatever the site says
    location: str
    url: str
    photos: list[str] = field(default_factory=list)
    created_at: int = 0
    added: int = 0
    brand_slug: str = ""
    model_slug: str = ""
    seller_type: str = ""
    city: str = ""
    site: str = "dubizzle"
    currency: str = "AED"
    price_aed: int | None = None  # price in dirhams for the filters; for dubizzle it is the same as price

    def __post_init__(self):
        for name in TEXT_FIELDS:
            value = getattr(self, name)
            if isinstance(value, str):
                setattr(self, name, whole_text(value))

    @property
    def aed(self) -> int | None:
        return self.price if self.currency == "AED" else self.price_aed


class NoData(Exception):
    pass


def _en(value):
    if isinstance(value, dict):
        return value.get("en")
    return value


def _details(hit: dict) -> dict:
    out = {}
    for item in (hit.get("details") or {}).values():
        if isinstance(item, dict) and item.get("slug"):
            out[item["slug"]] = (item.get("en") or {}).get("value")
    return out


def _int(value) -> int | None:
    if isinstance(value, bool):
        return None
    number = None
    if isinstance(value, (int, float)) and value == value and abs(value) < INT_LIMIT:
        number = int(value)
    elif isinstance(value, str) and value.strip().isascii() and value.strip().isdigit() and len(value.strip()) < 16:
        number = int(value.strip())
    return number


def _slugs(hit) -> list[str]:
    category = hit.get("category") if isinstance(hit, dict) else None
    raw = category.get("slug") if isinstance(category, dict) else None
    return [s for s in raw if isinstance(s, str)] if isinstance(raw, list) else []


def _big_photo(url: str) -> str:
    return re.sub(r"impolicy=[^&]+", "impolicy=dpc", url)


def _city(hit: dict, url: str) -> str:
    """City of the listing as in the site address: dubai, abudhabi, sharjah. Empty if unknown."""
    host = (urlsplit(url).hostname or "").lower() if isinstance(url, str) else ""
    if host.endswith(SITE_SUFFIX):
        sub = host[:-len(SITE_SUFFIX)]
        if SLUG.fullmatch(sub) and sub not in ("www", "uae"):
            return sub
    site = _en(hit.get("site"))
    return re.sub(r"[^a-z0-9]", "", site.lower())[:32] if isinstance(site, str) else ""


def car_from_hit(hit: dict) -> Car:
    d = _details(hit)
    url = _en(hit.get("absolute_url")) or hit.get("permalink") or ""
    places = _en(hit.get("location_list")) or _en(hit.get("places")) or []
    category = _en(hit.get("category")) or []
    slugs = _slugs(hit)
    photos = [_big_photo(p) for p in hit.get("photo_thumbnails") or [] if isinstance(p, str)]
    if not photos and isinstance(hit.get("photos"), dict) and hit["photos"].get("main"):
        photos = [hit["photos"]["main"]]
    return Car(
        id=int(hit["id"]),
        title=(_en(hit.get("name")) or "").strip(),
        make=str(d.get("make") or (category[1] if len(category) > 1 else "")),
        model=str(d.get("model") or (category[2] if len(category) > 2 else "")),
        price=_int(hit.get("price")) or _int(d.get("price")),
        year=_int(d.get("year")),
        km=_int(d.get("kilometers")),
        specs=str(d.get("regional_specs") or ""),
        seller=SELLERS.get(hit.get("seller_type"), str(d.get("seller_type") or "")),
        location=", ".join(places[1:4]) if len(places) > 1 else ", ".join(places),
        url=url,
        photos=photos,
        created_at=_int(hit.get("created_at")) or 0,
        added=_int(hit.get("added")) or 0,
        brand_slug=slugs[1] if len(slugs) > 1 else "",
        model_slug=slugs[2] if len(slugs) > 2 else "",
        seller_type=hit.get("seller_type") if isinstance(hit.get("seller_type"), str) else "",
        city=_city(hit, url),
    )


def _find_action(node, name: str = LISTINGS_ACTION, depth: int = 0):
    if depth > 12 or not isinstance(node, (dict, list)):
        return None
    if isinstance(node, dict):
        if node.get("type") == name and isinstance(node.get("payload"), dict):
            return node["payload"]
        children = node.values()
    else:
        children = node
    for child in children:
        found = _find_action(child, name, depth + 1)
        if found is not None:
            return found
    return None


def page_data(html: str) -> dict:
    m = NEXT_DATA.search(html)
    if not m:
        raise NoData("the page has no listings, the site shows a check or refuses")
    try:
        data = json.loads(m.group(1))
    except ValueError:
        raise NoData("the data of the page cannot be read") from None
    if not isinstance(data, dict) or _find_action(data) is None:
        raise NoData("the data of the page has no listings")
    return data


def parse_listing_page(html: str) -> tuple[list[Car], int | None]:
    return cars_from(page_data(html))


def models_from(data: dict, brand: str) -> tuple[str, list[tuple[str, str]]]:
    payload = _find_action(data, FILTERS_ACTION)
    own, prefix = f"{CATEGORY_ROOT}/{brand}", f"{CATEGORY_ROOT}/{brand}/"
    found: dict[str, str] = {}
    names: list[str] = []

    def walk(node, depth: int = 0) -> None:
        if depth > 12:
            return
        if isinstance(node, dict):
            value, label = node.get("value"), _en(node.get("label"))
            if isinstance(value, str) and isinstance(label, str) and label.strip():
                slug = value[len(prefix):] if value.startswith(prefix) else ""
                if SLUG.fullmatch(slug):
                    found.setdefault(slug, label.strip()[:60])
                elif value == own and label.strip().lower().startswith("all in "):
                    names.append(label.strip()[7:].strip()[:40])
            for child in node.values():
                walk(child, depth + 1)
        elif isinstance(node, list):
            for child in node:
                walk(child, depth + 1)

    walk(payload)
    if not names:
        for hit in (_find_action(data) or {}).get("hits") or []:
            category = _en(hit.get("category")) if isinstance(hit, dict) else None
            slugs = _slugs(hit)
            if isinstance(category, list) and len(category) > 1 and len(slugs) > 1 \
                    and slugs[1] == brand and isinstance(category[1], str):
                names.append(category[1].strip()[:40])
                break
    return (names[0] if names and names[0] else ""), list(found.items())


def cars_from(data: dict) -> tuple[list[Car], int | None]:
    payload = _find_action(data)
    if payload is None:
        raise NoData("the data of the page has no listings")
    cars = []
    for hit in payload.get("hits") or []:
        try:
            cars.append(car_from_hit(hit))
        except (KeyError, TypeError, ValueError):
            continue
    total = (payload.get("pagination") or {}).get("totalHits")
    return cars, total
