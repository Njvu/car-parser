"""Settings from the app: how they are checked, stored and compared with cars and lots.

to_wire makes the JSON that the app works with: "b" has brands with their models, "ym" years of single models, pmin to
kmax are the limits for price (AED), year and mileage, "auc" is the same set for auctions."""
import json
import math
import re
import time
from dataclasses import dataclass, field
from datetime import datetime

from carbot.auctions import AUCTION_SOURCES, LIVE_WINDOW, US_STATES, Lot, damage_kind, lot_state, sale_time, source_name
from carbot.catalog import Catalog, city_name
from carbot.i18n import DEFAULT_LANG, LANGS, t
from carbot.money import CURRENCIES, FALLBACK, amount, from_aed
from carbot.parser import Car
from carbot.sites import DEFAULT_SITES, DUBIZZLE, SITES

VERSION = 1
PAYLOAD_MAX = 16384
MY_MAX = 100
YEARS_MAX = 2000
SELLERS = ("any", "owner", "dealer")
MONEY_MAX = 10_000_000_000
KM_MAX = 100_000_000
YEAR_MIN = 1950
ANY_CITY = "any"
KEYS = ("v", "cur", "lang", "paused", "drops", "my", "b", "ym", "pmin", "pmax", "ymin", "ymax", "kmin", "kmax",
        "seller", "gcc", "city", "sites", "auc")
AUC_KEYS = ("my", "b", "ym", "pmin", "pmax", "ymin", "ymax", "kmin", "kmax", "src", "dmg", "bn", "st", "when")
SOURCES_MAX = 50
STATES_MAX = 100
DAMAGE = ("any", "noserious", "light", "none")  # see auctions.damage_kind
WHEN = {"any": None, "24h": 24 * 3600, "3d": 3 * 24 * 3600, "7d": 7 * 24 * 3600}  # how soon the sale is


class PrefsError(ValueError):
    """Something is wrong in the settings. text(lang) explains it in the language of the app."""

    def __init__(self, code: str, /, **kw):
        self.code, self.kw = code, kw
        super().__init__(t("en", code, **kw))

    def text(self, lang: str) -> str:
        return t(lang, self.code, **self.kw)


@dataclass(frozen=True)
class Prefs:
    brands: dict[str, tuple[str, frozenset[str]]] = field(default_factory=dict)
    currency: str = "AED"
    paused: bool = False
    drops: bool = True
    price_min: int | None = None
    price_max: int | None = None
    year_min: int | None = None
    km_max: int | None = None
    year_max: int | None = None
    km_min: int | None = None
    seller: str = "any"
    gcc: bool = False
    city: str = ANY_CITY
    sites: frozenset[str] = frozenset(DEFAULT_SITES)
    mine: tuple[str, ...] = ()  # brands in your list, switched off ones too
    years: dict[str, tuple[int | None, int | None]] = field(default_factory=dict)  # "brand/model" -> (from, to)
    lang: str = DEFAULT_LANG
    auc: "AucFilter | None" = None  # None means the same brands as for listings


def _all_auctions() -> frozenset[str]:
    return frozenset(AUCTION_SOURCES)


@dataclass(frozen=True)
class AucFilter:
    """Filter of the "Auctions" tab: its own brands, models, price, year and mileage, plus what only auctions have."""
    brands: dict[str, tuple[str, frozenset[str]]] = field(default_factory=dict)
    mine: tuple[str, ...] = ()
    years: dict[str, tuple[int | None, int | None]] = field(default_factory=dict)
    price_min: int | None = None
    price_max: int | None = None
    year_min: int | None = None
    year_max: int | None = None
    km_min: int | None = None
    km_max: int | None = None
    sources: frozenset[str] = field(default_factory=_all_auctions)  # keys of AUCTION_SOURCES, empty means none
    damage: str = "any"  # one of DAMAGE
    buy_now: bool = False  # only lots with a "Buy now" price
    states: frozenset[str] = frozenset()  # codes of US states, empty means all
    when: str = "any"  # one of WHEN


def _same_auc(brands: dict, mine: tuple[str, ...], years: dict) -> AucFilter:
    """Default auction filter: brands and models of the listings, all auctions, no other limits."""
    return AucFilter(brands=dict(brands), mine=tuple(mine), years=dict(years))


def auction_filter(prefs: Prefs) -> AucFilter:
    """Auction filter, by default with the brands of the listings."""
    return prefs.auc if prefs.auc is not None else _same_auc(prefs.brands, prefs.mine, prefs.years)


def _default_sites(catalog: Catalog) -> frozenset[str]:
    """dubizzle if it is available, otherwise the first site."""
    picked = [s for s in DEFAULT_SITES if s in catalog.sites]
    return frozenset(picked or catalog.sites[:1])


def default_prefs(catalog: Catalog, lang: str = DEFAULT_LANG) -> Prefs:
    starters = catalog.defaults()
    brands = {slug: ("*", frozenset()) for slug in starters}
    return Prefs(brands=brands, sites=_default_sites(catalog), mine=tuple(starters),
                 lang=lang if lang in LANGS else DEFAULT_LANG, auc=_same_auc(brands, tuple(starters), {}))


def _flag(raw: dict, key: str, default: bool, prefix: str = "") -> bool:
    value = raw.get(key, default)
    if not isinstance(value, bool):
        raise PrefsError("err_flag", key=prefix + key)
    return value


def _number(raw: dict, key: str, low: int, high: int, prefix: str = "") -> int | None:
    value = raw.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise PrefsError("err_number", key=prefix + key, low=low, high=high)
    return value


def _limits(raw: dict, prefix: str = "") -> tuple[int | None, ...]:
    """(pmin, pmax, ymin, ymax, kmin, kmax), price in AED. prefix goes into the error text."""
    price_min = _number(raw, "pmin", 0, MONEY_MAX, prefix)
    price_max = _number(raw, "pmax", 0, MONEY_MAX, prefix)
    if price_min is not None and price_max is not None and price_min > price_max:
        raise PrefsError("err_price_order")
    last_year = datetime.now().year + 1
    year_min = _number(raw, "ymin", YEAR_MIN, last_year, prefix)
    year_max = _number(raw, "ymax", YEAR_MIN, last_year, prefix)
    if year_min is not None and year_max is not None and year_min > year_max:
        raise PrefsError("err_year_order")
    km_min, km_max = _number(raw, "kmin", 0, KM_MAX, prefix), _number(raw, "kmax", 0, KM_MAX, prefix)
    if km_min is not None and km_max is not None and km_min > km_max:
        raise PrefsError("err_km_order")
    return price_min, price_max, year_min, year_max, km_min, km_max


def _choice(raw: dict, key: str, allowed: tuple[str, ...], default: str, prefix: str = "") -> str:
    value = raw.get(key, default)
    if not isinstance(value, str) or value not in allowed:
        raise PrefsError("err_choice", key=prefix + key, allowed=", ".join(allowed))
    return value


def _city(raw: dict, catalog: Catalog) -> str:
    value = raw.get("city", ANY_CITY)
    if not isinstance(value, str):
        raise PrefsError("err_city")
    return value if value in catalog.cities else ANY_CITY


def _sites(raw: dict, catalog: Catalog) -> frozenset[str]:
    value = raw.get("sites")
    if value is None:
        return _default_sites(catalog)
    if not isinstance(value, list) or len(value) > 50 or not all(isinstance(v, str) for v in value):
        raise PrefsError("err_sites")
    picked = frozenset(v for v in value if v in catalog.sites)
    # All chosen sites were removed from SITES: do not leave the list empty
    return picked if picked or not value else _default_sites(catalog)


def _rule(value, known: dict[str, str]) -> tuple[str, frozenset[str]] | None:
    if value == "*":
        return "*", frozenset()
    if not isinstance(value, dict) or len(value) != 1:
        raise PrefsError("err_rule")
    mode, items = next(iter(value.items()))
    if mode not in ("only", "except") or not isinstance(items, list) or len(items) > 1000 \
            or not all(isinstance(i, str) for i in items):
        raise PrefsError("err_rule_list")
    everything = frozenset(known)
    picked = frozenset(i for i in items if i in everything)
    wanted, unwanted = (picked, everything - picked) if mode == "only" else (everything - picked, picked)
    if not unwanted and (mode == "except" or wanted):
        return "*", frozenset()
    if not wanted:
        return None
    return mode, picked


def _mine(raw: dict, catalog: Catalog, active: dict) -> tuple[str, ...]:
    """Your list of brands. Without "my" it is the default brands plus everything that is switched on."""
    value = raw.get("my")
    if value is None:
        listed = catalog.defaults()
    elif not isinstance(value, list) or len(value) > MY_MAX or not all(isinstance(v, str) for v in value):
        raise PrefsError("err_my")
    else:
        listed = value
    out = list(dict.fromkeys(s for s in listed if s in catalog.brands))
    out += [s for s in active if s not in out]  # a switched on brand is always in the list
    return tuple(out)


def selected(rule: tuple[str, frozenset[str]], model: str) -> bool:
    mode, models = rule
    return mode == "*" or (mode == "only" and model in models) or (mode == "except" and model not in models)


def _years(raw: dict, catalog: Catalog, active: dict) -> dict[str, tuple[int | None, int | None]]:
    value = raw.get("ym", {})
    if not isinstance(value, dict) or len(value) > YEARS_MAX:
        raise PrefsError("err_ym")
    last_year = datetime.now().year + 1
    out = {}
    for key, pair in value.items():
        if not isinstance(pair, list) or len(pair) != 2 or not all(
                y is None or (isinstance(y, int) and not isinstance(y, bool) and YEAR_MIN <= y <= last_year)
                for y in pair):
            raise PrefsError("err_ym_years", low=YEAR_MIN, high=last_year)
        lo, hi = pair
        if lo is not None and hi is not None and lo > hi:
            raise PrefsError("err_ym_order")
        brand, _, model = key.partition("/") if isinstance(key, str) else ("", "", "")
        rule = active.get(brand)
        # Years are kept only for models that are switched on
        if rule and model in catalog.brands[brand].models and selected(rule, model) and (lo, hi) != (None, None):
            out[f"{brand}/{model}"] = (lo, hi)
    return out


def _brands(picked, catalog: Catalog) -> dict[str, tuple[str, frozenset[str]]]:
    """brand -> "*" | {"only": [...]} | {"except": [...]}. Unknown brands are dropped."""
    if not isinstance(picked, dict) or len(picked) > 200:
        raise PrefsError("err_brands")
    brands = {}
    for slug, brand in catalog.brands.items():
        if slug in picked:
            rule = _rule(picked[slug], brand.models)
            if rule:
                brands[slug] = rule
    return brands


def _auction_sources(value) -> frozenset[str]:
    """No list means all auctions, an empty one means none."""
    if value is None:
        return _all_auctions()
    if not isinstance(value, list) or len(value) > SOURCES_MAX or not all(isinstance(v, str) for v in value):
        raise PrefsError("err_auc_src")
    picked = frozenset(v for v in value if v in AUCTION_SOURCES)
    return picked if picked or not value else _all_auctions()


def _states(value) -> frozenset[str]:
    """Codes of US states, any case. No list or an empty one means all states."""
    if value is None:
        return frozenset()
    if not isinstance(value, list) or len(value) > STATES_MAX or not all(isinstance(v, str) for v in value):
        raise PrefsError("err_auc_st")
    codes = frozenset(v.strip().upper() for v in value)
    if not codes <= US_STATES.keys():
        raise PrefsError("err_auc_st")
    return codes


def _auc(raw: dict, catalog: Catalog, brands: dict, mine: tuple[str, ...], years: dict) -> AucFilter:
    """Auction filter. Missing brands, models and years are taken from the listings, everything else is not limited."""
    value = raw.get("auc")
    if value is None:
        return _same_auc(brands, mine, years)
    if not isinstance(value, dict):
        raise PrefsError("err_auc")
    picked = value.get("b")
    own = dict(brands) if picked is None else _brands(picked, catalog)
    listed = value.get("my")
    own_years = value.get("ym")
    price_min, price_max, year_min, year_max, km_min, km_max = _limits(value, "auc.")
    given = {key: item for key, item in value.items() if item is not None}  # null is the same as no key
    return AucFilter(
        brands=own,
        mine=_mine({"my": list(mine) if listed is None else listed}, catalog, own),
        years=_years({"ym": {k: list(v) for k, v in years.items()} if own_years is None else own_years}, catalog, own),
        price_min=price_min, price_max=price_max, year_min=year_min, year_max=year_max, km_min=km_min, km_max=km_max,
        sources=_auction_sources(value.get("src")),
        damage=_choice(given, "dmg", DAMAGE, "any", "auc."),
        buy_now=_flag(given, "bn", False, "auc."),
        states=_states(value.get("st")),
        when=_choice(given, "when", tuple(WHEN), "any", "auc."),
    )


def parse_prefs(raw, catalog: Catalog) -> Prefs:
    if not isinstance(raw, dict):
        raise PrefsError("err_object")
    if raw.get("v", VERSION) != VERSION:
        raise PrefsError("err_version")
    brands = _brands(raw.get("b", {}), catalog)
    price_min, price_max, year_min, year_max, km_min, km_max = _limits(raw)
    mine, years = _mine(raw, catalog, brands), _years(raw, catalog, brands)
    return Prefs(
        brands=brands,
        currency=_choice(raw, "cur", CURRENCIES, "AED"),
        # an unknown language is not a reason to lose the rest of the settings
        lang=raw.get("lang") if raw.get("lang") in LANGS else DEFAULT_LANG,
        paused=_flag(raw, "paused", False),
        drops=_flag(raw, "drops", True),
        price_min=price_min,
        price_max=price_max,
        year_min=year_min,
        year_max=year_max,
        km_min=km_min,
        km_max=km_max,
        seller=_choice(raw, "seller", SELLERS, "any"),
        gcc=_flag(raw, "gcc", False),
        city=_city(raw, catalog),
        sites=_sites(raw, catalog),
        mine=mine,
        years=years,
        auc=_auc(raw, catalog, brands, mine, years),
    )


def parse_payload(text, catalog: Catalog) -> Prefs:
    if not isinstance(text, str) or len(text.encode("utf-8")) > PAYLOAD_MAX:
        raise PrefsError("err_too_big")
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError):
        raise PrefsError("err_garbled") from None
    return parse_prefs(raw, catalog)


def _wire_brands(brands: dict) -> dict:
    return {slug: "*" if mode == "*" else {mode: sorted(models)} for slug, (mode, models) in brands.items()}


def _wire_years(years: dict) -> dict:
    return {key: list(pair) for key, pair in sorted(years.items())}


def auc_wire(auc: AucFilter) -> dict:
    return {
        "my": list(auc.mine), "b": _wire_brands(auc.brands), "ym": _wire_years(auc.years),
        "pmin": auc.price_min, "pmax": auc.price_max, "ymin": auc.year_min, "ymax": auc.year_max,
        "kmin": auc.km_min, "kmax": auc.km_max,
        "src": [key for key in AUCTION_SOURCES if key in auc.sources],
        "dmg": auc.damage, "bn": auc.buy_now, "st": sorted(auc.states), "when": auc.when,
    }


def to_wire(prefs: Prefs) -> dict:
    return {
        "v": VERSION, "cur": prefs.currency, "lang": prefs.lang, "paused": prefs.paused, "drops": prefs.drops,
        "my": list(prefs.mine), "b": _wire_brands(prefs.brands), "ym": _wire_years(prefs.years),
        "pmin": prefs.price_min, "pmax": prefs.price_max, "ymin": prefs.year_min, "ymax": prefs.year_max,
        "kmin": prefs.km_min, "kmax": prefs.km_max,
        "seller": prefs.seller, "gcc": prefs.gcc, "city": prefs.city,
        "sites": [key for key in SITES if key in prefs.sites],
        "auc": auc_wire(auction_filter(prefs)),
    }


def dump(prefs: Prefs) -> str:
    return json.dumps(to_wire(prefs), ensure_ascii=False, separators=(",", ":"))


def load(text: str | None, catalog: Catalog) -> Prefs:
    if not text:
        return default_prefs(catalog)
    try:
        raw = json.loads(text)
        try:
            return parse_prefs(raw, catalog)
        except PrefsError:
            if not isinstance(raw, dict) or "auc" not in raw:
                raise
            # only the auction filter is broken: keep the rest
            return parse_prefs({key: value for key, value in raw.items() if key != "auc"}, catalog)
    except (PrefsError, ValueError):
        return default_prefs(catalog)


def matches(prefs: Prefs, car: Car, brand: str) -> bool:
    """Whether a listing passes the filters."""
    rule = prefs.brands.get(brand)
    if not rule:
        return False
    mode, models = rule
    if car.site not in prefs.sites:
        return False
    uae = car.site == DUBIZZLE
    if uae and prefs.city != ANY_CITY and car.city != prefs.city:
        return False
    if mode == "only" and car.model_slug not in models:
        return False
    if mode == "except" and car.model_slug in models:
        return False
    own = prefs.years.get(f"{brand}/{car.model_slug}") if car.model_slug else None
    price = car.aed
    if prefs.price_min is not None and (price is None or price < prefs.price_min):
        return False
    if prefs.price_max is not None and (price is None or price > prefs.price_max):
        return False
    # Years of the model itself win over the general ones
    year_min, year_max = own if own else (prefs.year_min, prefs.year_max)
    if year_min is not None and (car.year is None or car.year < year_min):
        return False
    if year_max is not None and (car.year is None or car.year > year_max):
        return False
    if prefs.km_min is not None and (car.km is None or car.km < prefs.km_min):
        return False
    if prefs.km_max is not None and (car.km is None or car.km > prefs.km_max):
        return False
    if prefs.seller == "owner" and car.seller_type != "OW":
        return False
    if prefs.seller == "dealer" and car.seller_type == "OW":
        return False
    if uae and prefs.gcc and not car.specs.strip().lower().startswith("gcc"):
        return False
    return True


# ---------- auction lots ----------

YEAR_AHEAD = re.compile(r"^\s*(?:19|20)\d\d(?=\s)")  # "2021 PORSCHE 911": the year in front of the title


def _whole(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def lot_model(catalog: Catalog, lot: dict, cache: dict | None = None) -> str:
    """Model of the lot in the catalog: by its model, then by its title. Empty if not recognised.
    cache is a dictionary for one request, the same names are not parsed twice."""
    brand = lot.get("brand_slug")
    if not isinstance(brand, str) or brand not in catalog.brands:
        return ""
    for text in (lot.get("model"), lot.get("title")):
        if not isinstance(text, str) or not text.strip():
            continue
        key = (brand, YEAR_AHEAD.sub("", text).strip())
        slug = cache.get(key) if cache is not None else None
        if slug is None:
            slug = catalog.model_slug(*key)
            if cache is not None:
                cache[key] = slug
        if slug:
            return slug
    return ""


def lot_aed(lot: dict, rates: dict | None = None) -> int | None:
    """Price of the lot in AED: the current bid, or "Buy now" if there are no bids. None if unknown."""
    for key in ("bid", "buy_now"):
        value = lot.get(key)
        if _positive(value):
            currency = lot.get("currency") if isinstance(lot.get("currency"), str) else ""
            rate = (rates or FALLBACK).get(currency.strip().upper() or "USD")
            return round(value * rate) if rate else None
    return None


def _positive(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def lot_soon(lot: dict, when: str, now: float | None = None) -> bool:
    """The sale is within the chosen window. A running sale fits any window, an unknown date fits only "any"."""
    span = WHEN.get(when)
    if span is None:
        return True
    sale = sale_time(lot.get("sale_at"))
    now = time.time() if now is None else now
    return bool(sale) and now - LIVE_WINDOW < sale <= now + span


def lot_matches(auc: AucFilter, lot, catalog: Catalog, cache: dict | None = None, now: float | None = None) -> bool:
    """Whether a lot (Lot or Lot.wire()) passes the auction filter.

    A lot with an unknown model is shown unless only some models are chosen. A lot without a price is hidden only by
    the lowest price, because lots without bids often have none."""
    data = lot.wire() if isinstance(lot, Lot) else lot
    if not isinstance(data, dict):
        return False
    brand = data.get("brand_slug")
    rule = auc.brands.get(brand) if isinstance(brand, str) else None
    if not rule or data.get("source") not in auc.sources:
        return False
    if auc.states and lot_state(data.get("location")) not in auc.states:
        return False
    if auc.damage != "any":
        kind = damage_kind(data.get("damage"))
        allowed = {"noserious": ("none", "light", "other"), "light": ("none", "light"), "none": ("none",)}
        if kind not in allowed.get(auc.damage, (kind,)):
            return False
    if auc.buy_now and not _positive(data.get("buy_now")):
        return False
    if not lot_soon(data, auc.when, now):
        return False
    model = lot_model(catalog, data, cache)
    if (model and not selected(rule, model)) or (not model and rule[0] == "only"):
        return False
    own = auc.years.get(f"{brand}/{model}") if model else None
    year_min, year_max = own if own else (auc.year_min, auc.year_max)
    year, km = _whole(data.get("year")), _whole(data.get("km"))
    if year_min is not None and (year is None or year < year_min):
        return False
    if year_max is not None and (year is None or year > year_max):
        return False
    if auc.km_min is not None and (km is None or km < auc.km_min):
        return False
    if auc.km_max is not None and (km is None or km > auc.km_max):
        return False
    if auc.price_min is not None or auc.price_max is not None:
        price = lot_aed(data, catalog.rates)
        if auc.price_min is not None and (price is None or price < auc.price_min):
            return False
        if auc.price_max is not None and price is not None and price > auc.price_max:
            return False
    return True


def _money(aed: int, currency: str, rates: dict | None = None) -> str:
    return amount(from_aed(aed, currency, rates, nice=True), currency)


def uae_area(prefs: Prefs, lang: str | None = None) -> str:
    """The whole country or the chosen city."""
    lang = lang or prefs.lang
    return t(lang, "whole_country") if prefs.city == ANY_CITY else city_name(prefs.city, lang)


def _km(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def _limit_items(limits, lang: str, currency: str, rates: dict | None) -> list[str]:
    """Price, year and mileage in words. limits is Prefs or AucFilter, the fields are the same."""
    items = []
    if limits.price_min is not None:
        items.append(t(lang, "f_price_from", value=_money(limits.price_min, currency, rates)))
    if limits.price_max is not None:
        items.append(t(lang, "f_price_to", value=_money(limits.price_max, currency, rates)))
    if limits.year_min is not None:
        items.append(t(lang, "f_year_from", year=limits.year_min))
    if limits.year_max is not None:
        items.append(t(lang, "f_year_to", year=limits.year_max))
    if limits.km_min is not None:
        items.append(t(lang, "f_km_from", km=_km(limits.km_min)))
    if limits.km_max is not None:
        items.append(t(lang, "f_km_to", km=_km(limits.km_max)))
    return items


STATES_SHOWN = 6  # the rest is shown as "+N"


def _brands_line(rules: dict, catalog: Catalog, lang: str) -> str:
    """"Ferrari (2 of 3), Bugatti (all models)"."""
    names = []
    for slug, brand in catalog.brands.items():
        mode, models = rules.get(slug) or ("", ())
        total = len(brand.models)
        if mode == "*":
            names.append(t(lang, "sum_all_models", brand=brand.name))
        elif mode:
            count = len(models) if mode == "only" else max(total - len(models), 0)
            names.append(t(lang, "sum_some_models", brand=brand.name, count=count, total=total))
    return ", ".join(names) if names else t(lang, "sum_nothing")


def auction_summary(prefs: Prefs, catalog: Catalog) -> str:
    """The auction filter in one line."""
    lang, auc = prefs.lang, auction_filter(prefs)
    if auc.brands and auc.brands == prefs.brands:
        parts = [t(lang, "sum_auc_same")]
    else:
        parts = [_brands_line(auc.brands, catalog, lang)]
    every = list(AUCTION_SOURCES)
    if not auc.sources:
        parts.append(t(lang, "sum_auc_no_sources"))
    elif any(key not in auc.sources for key in every):
        parts.append(t(lang, "sum_auc_only", names=", ".join(source_name(k) for k in every if k in auc.sources)))
    if auc.states:
        codes, more = sorted(auc.states), len(auc.states) - STATES_SHOWN
        parts.append(t(lang, "sum_auc_states", codes=", ".join(codes[:STATES_SHOWN]) + (f" +{more}" if more > 0 else "")))
    limits = _limit_items(auc, lang, prefs.currency, catalog.rates)
    if auc.damage != "any":
        limits.append(t(lang, f"sum_auc_dmg_{auc.damage}"))
    if auc.buy_now:
        limits.append(t(lang, "sum_auc_bn"))
    if auc.when != "any":
        limits.append(t(lang, f"sum_auc_when_{auc.when}"))
    if limits:
        parts.append(", ".join(limits))
    return t(lang, "sum_auctions", items="; ".join(parts))


def summary(prefs: Prefs, catalog: Catalog) -> list[str]:
    """The settings in words, line by line."""
    lang = prefs.lang
    out = [t(lang, "sum_brands", items=_brands_line(prefs.brands, catalog, lang))]
    if prefs.years:
        spans = []
        for key, (lo, hi) in prefs.years.items():
            brand, _, model = key.partition("/")
            name = catalog.brands[brand].models.get(model, model) if brand in catalog.brands else model
            span = f"{lo}-{hi}" if lo and hi else (t(lang, "year_from", year=lo) if lo else t(lang, "year_to", year=hi))
            spans.append(f"{name} {span}")
        out.append(t(lang, "sum_years", items="; ".join(spans)))
    if len(catalog.sites) > 1:
        names = [SITES[k].country_in(lang) + (f" ({uae_area(prefs, lang)})" if k == DUBIZZLE else "")
                 for k in catalog.sites if k in prefs.sites]
        out.append(t(lang, "sum_countries", items=", ".join(names) if names else t(lang, "sum_nothing")))
    elif len(catalog.cities) > 1:
        out.append(t(lang, "sum_city", city=uae_area(prefs, lang)))
    out.append(t(lang, "sum_currency", cur=prefs.currency))
    filters = _limit_items(prefs, lang, prefs.currency, catalog.rates)
    if prefs.seller != "any":
        filters.append(t(lang, "f_owners" if prefs.seller == "owner" else "f_dealers"))
    if prefs.gcc:
        filters.append(t(lang, "f_gcc") + (t(lang, "f_gcc_uae") if len(prefs.sites) > 1 else ""))
    out.append(t(lang, "sum_filters", items=", ".join(filters) if filters else t(lang, "sum_none")))
    out.append(auction_summary(prefs, catalog))
    out.append(t(lang, "sum_drops", state=t(lang, "drops_on" if prefs.drops else "drops_off")))
    if prefs.paused:
        out.append(t(lang, "sum_paused"))
    return out
