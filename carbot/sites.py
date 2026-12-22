"""Listing sites. The key of a site is stored in the settings and in the database, so do not rename it."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Site:
    key: str
    name: str
    country: str
    flag: str
    currency: str
    domain: str
    country_en: str = ""

    def country_in(self, lang: str) -> str:
        return self.country_en if lang == "en" and self.country_en else self.country


DUBIZZLE = "dubizzle"
MOBILEDE = "mobilede"

SITES: dict[str, Site] = {s.key: s for s in (
    Site(DUBIZZLE, "Dubizzle", "ОАЭ", "🇦🇪", "AED", "dubizzle.com", "UAE"),
    Site("encar", "Encar", "Корея", "🇰🇷", "KRW", "encar.com", "Korea"),
    Site("carsensor", "Carsensor", "Япония", "🇯🇵", "JPY", "carsensor.net", "Japan"),
    Site("autotrader", "AutoTrader.ca", "Канада", "🇨🇦", "CAD", "autotrader.ca", "Canada"),
    # Read through Bright Data. Without BRIGHTDATA_API_KEY the site is left out (see Settings.from_env).
    Site(MOBILEDE, "mobile.de", "Германия", "🇩🇪", "EUR", "mobile.de", "Germany"),
)}

DEFAULT_SITES = (DUBIZZLE,)
# mobile.de also lists dealers from other countries, the address then ends with a country code ("Heerlen, NL").
NEIGHBOURS = {
    "AT": ("Австрия", "Austria"), "BE": ("Бельгия", "Belgium"), "BG": ("Болгария", "Bulgaria"),
    "CH": ("Швейцария", "Switzerland"), "CZ": ("Чехия", "Czechia"), "DK": ("Дания", "Denmark"),
    "EE": ("Эстония", "Estonia"), "ES": ("Испания", "Spain"), "FI": ("Финляндия", "Finland"),
    "FR": ("Франция", "France"), "GB": ("Великобритания", "United Kingdom"), "GR": ("Греция", "Greece"),
    "HR": ("Хорватия", "Croatia"), "HU": ("Венгрия", "Hungary"), "IE": ("Ирландия", "Ireland"),
    "IT": ("Италия", "Italy"), "LI": ("Лихтенштейн", "Liechtenstein"), "LT": ("Литва", "Lithuania"),
    "LU": ("Люксембург", "Luxembourg"), "LV": ("Латвия", "Latvia"), "MC": ("Монако", "Monaco"),
    "NL": ("Нидерланды", "Netherlands"), "NO": ("Норвегия", "Norway"), "PL": ("Польша", "Poland"),
    "PT": ("Португалия", "Portugal"), "RO": ("Румыния", "Romania"), "SE": ("Швеция", "Sweden"),
    "SI": ("Словения", "Slovenia"), "SK": ("Словакия", "Slovakia"),
}


def latest_key(site: str, brand: str) -> str:
    """Key in the "latest cars" cache: just the brand for dubizzle, "site:brand" for the others."""
    return brand if site == DUBIZZLE else f"{site}:{brand}"


def site_of(key: str) -> Site:
    return SITES.get(key) or SITES[DUBIZZLE]


def parse_sites(raw: str | None) -> list[str]:
    """SITES from .env: keys separated by commas. Empty or "all" means every site."""
    text = (raw or "").strip().lower()
    if not text or text == "all":
        return list(SITES)
    out = []
    for part in text.split(","):
        key = part.strip()
        if not key:
            continue
        if key not in SITES:
            raise ValueError(f"SITES: use {', '.join(SITES)} or all, not {key!r}")
        if key not in out:
            out.append(key)
    return out
