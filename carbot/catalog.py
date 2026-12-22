"""Catalog of brands, models, cities and sites. The app reads it as /catalog.json, the file is data/catalog.json."""
import json
import logging
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from carbot.brand_models import FALLBACK_MODELS
from carbot.brands import MAKES
from carbot.money import CURRENCIES, FALLBACK
from carbot.parser import SLUG
from carbot.sites import DUBIZZLE, SITES

log = logging.getLogger(__name__)

SEED_FILE = Path(__file__).with_name("models_seed.json")  # models known before the first visit to dubizzle
CITY_NAMES = {"dubai": "Дубай", "abudhabi": "Абу-Даби", "sharjah": "Шарджа", "ajman": "Аджман"}
CITY_NAMES_EN = {"dubai": "Dubai", "abudhabi": "Abu Dhabi", "sharjah": "Sharjah", "ajman": "Ajman"}
DEFAULT_CITIES = ("dubai", "abudhabi")
MODELS_MAX = 400


def city_name(slug: str, lang: str = "ru") -> str:
    names = CITY_NAMES_EN if lang == "en" else CITY_NAMES
    return names.get(slug, slug)


@dataclass
class Brand:
    slug: str
    name: str
    models: dict[str, str] = field(default_factory=dict)
    default: bool = True  # switched on until you choose brands in the app


# Words that sites write before the model and that are not part of it
BRAND_WORDS = {"mercedes", "benz", "mercedes-benz", "mercedes-amg", "new", "the", "all"} | {
    word for make in MAKES.values() for word in re.split(r"[^a-z0-9]+", make.name.lower()) if word}


def _latin(text: str) -> str:
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")


def pretty(slug: str) -> str:
    return "-".join(part.capitalize() for part in slug.split("-"))


def model_words(text: str) -> list[str]:
    """Words of a model name without the brand in front: "Ferrari Enzo" -> ["enzo"]."""
    words = [w for w in re.split(r"[^a-z0-9]+", _latin(text).lower()) if w]
    while words and words[0] in BRAND_WORDS:
        words = words[1:]
    return words


class Catalog:
    def __init__(self, path: Path, brands: list[str], cities: list[str] | None = None,
                 sites: list[str] | None = None, extra: list[str] | None = None,
                 names: dict[str, str] | None = None, seed: Path | None = None):
        """brands are switched on at the first start, extra are the ones you can add in the app.
        seed is a file with models to begin with while path does not exist yet."""
        self.path = path
        self.version = 0
        self.updated = ""  # day of the last change in brands, models, cities or sites
        self.cities = [c for c in dict.fromkeys(cities or DEFAULT_CITIES) if c in CITY_NAMES]
        self.sites = [k for k in SITES if k in (sites or [DUBIZZLE])]
        self.rates: dict[str, float] = dict(FALLBACK)  # AED per unit, Runner puts live rates here
        self.brands: dict[str, Brand] = {}
        names = names or {}
        for slugs, default in ((brands, True), (extra or [], False)):
            for slug in slugs:
                if SLUG.fullmatch(slug):
                    self.brands.setdefault(slug, Brand(slug, names.get(slug) or pretty(slug), default=default))
        self._listed = ""  # the same as _saved without exchange rates
        self._saved = self._load()
        if not self._saved and seed:
            self._sow(seed)

    def _load(self) -> str:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
        if not isinstance(raw, dict):
            return ""
        self.version = raw.get("version") if isinstance(raw.get("version"), int) else 0
        self.updated = raw.get("updated") if isinstance(raw.get("updated"), str) else ""
        for item in raw.get("brands") if isinstance(raw.get("brands"), list) else []:
            brand = self.brands.get(item.get("slug")) if isinstance(item, dict) else None
            if not brand:
                continue
            if isinstance(item.get("name"), str) and item["name"].strip():
                brand.name = item["name"].strip()[:40]
            for model in item.get("models") if isinstance(item.get("models"), list) else []:
                if isinstance(model, dict) and isinstance(model.get("slug"), str) and SLUG.fullmatch(model["slug"]) \
                        and isinstance(model.get("name"), str) and len(brand.models) < MODELS_MAX:
                    brand.models[model["slug"]] = model["name"]
        self._listed = self._shape({**raw, "rates": None})
        return self._shape(raw)

    def _sow(self, seed: Path) -> None:
        for slug, models in json.loads(seed.read_text(encoding="utf-8")).items():
            if slug in self.brands:
                self.brands[slug].models = {model: name for model, name in models}

    @staticmethod
    def _shape(doc: dict) -> str:
        return json.dumps({key: doc.get(key) for key in ("brands", "cities", "sites", "rates")}, ensure_ascii=False,
                          sort_keys=True)

    def defaults(self) -> list[str]:
        return [b.slug for b in self.brands.values() if b.default]

    def learn(self, slug: str, name: str, models: list[tuple[str, str]]) -> bool:
        """Models from the dubizzle page of the brand go first, the ones known before stay after them."""
        brand = self.brands.get(slug)
        if not brand:
            return False
        changed = False
        if name and name != brand.name:
            brand.name, changed = name, True
        if models:
            merged = dict(models[:MODELS_MAX])
            for model_slug, model_name in brand.models.items():
                if len(merged) < MODELS_MAX:
                    merged.setdefault(model_slug, model_name)
            if list(merged.items()) != list(brand.models.items()):
                brand.models, changed = merged, True
        return changed

    def add_model(self, brand: str, slug: str, name: str) -> bool:
        """Adds a model to the end of the list. True if it was new."""
        item = self.brands.get(brand)
        if not item or not SLUG.fullmatch(slug) or slug in item.models or len(item.models) >= MODELS_MAX:
            return False
        item.models[slug] = name.strip()[:60]
        return True

    def knows(self, brand: str, slug: str, name: str) -> bool:
        """The model is already in the catalog: itself, in another spelling ("RX" and "RX-Series") or as a version of
        a known model ("Roma Spider" when there is "Roma"). X5 next to X5 M or iX1 next to iX are different models."""
        return slug in self.brands[brand].models or bool(self.model_slug(brand, name, start=True))

    def fill_up(self) -> int:
        """Adds models from the spare list that the catalog does not have. Returns how many were added."""
        added = 0
        for brand, item in self.brands.items():
            known = bool(item.models)
            for slug, name in FALLBACK_MODELS.get(brand, ()):
                if not known or not self.knows(brand, slug, name):
                    added += self.add_model(brand, slug, name)
        return added

    def aliases(self, brand: str) -> dict[str, str]:
        """Spellings of the models in one word and without the brand -> slug: "ferrari-enzo" and "Enzo" give
        ferrari-enzo. Names of the spare list count too: "F355" gives 355 if the catalog has 355."""
        known = self.brands[brand].models if brand in self.brands else {}
        spellings = list(known.items()) + [(s, n) for s, n in FALLBACK_MODELS.get(brand, ()) if s in known]
        out: dict[str, str] = {}
        for slug, name in spellings:
            for text in (slug, name):
                key = "".join(model_words(text))
                if key:
                    out.setdefault(key, slug)
        return out

    def model_slug(self, brand: str, name: str, start: bool = False) -> str:
        """Model name from any site ("911 Carrera S", "S 580 4MATIC", "G 63 AMG") -> model of the catalog (911,
        s-class, g-class). Empty if it is not recognised: such a listing matches only a brand chosen as a whole.
        start=True accepts only a model that the name begins with, word by word ("Roma Spider" -> roma)."""
        known = self.brands[brand].models if brand in self.brands else {}
        words = model_words(name)
        if len(words) > 1 and words[0] == "amg" and words[1] != "gt":
            words = words[1:]  # "AMG G 63" is a G-Class, "AMG GT" is a model of its own
        if not known or not words:
            return ""
        head = re.match(r"[a-z]+(?=\d*$)", words[0])  # "s", "gle", "s580" -> letters of the class
        letters = head.group(0) if head else ""
        if letters and "coupe" in words[1:] and f"{letters}-coupe" in known:
            return f"{letters}-coupe"
        if letters and f"{letters}-class" in known:
            return f"{letters}-class"
        if letters and f"{letters}-series" in known:  # Lexus "RX 350" -> rx-series
            return f"{letters}-series"
        for size in range(min(len(words), 4), 0, -1):
            slug = "-".join(words[:size])
            if slug in known:
                return slug
        aliases = self.aliases(brand)  # other spellings: "Enzo", "GTC4Lusso T", "F355 Spider"
        for size in range(min(len(words), 4), 0, -1):
            slug = aliases.get("".join(words[:size]))
            if slug:
                return slug
        if start:
            return ""
        if letters in known:
            return letters
        # If another model starts with the same word ("Silver Dawn" when there is Silver Spur), this is a model of its
        # own, not Dawn. A match of several words cannot be a coincidence: "Continental Flying Spur" is Flying Spur.
        family = any(slug.split("-")[0] == words[0] for slug in known)
        # The model is not at the beginning ("La Rose Noire Droptail"): take the longest one found inside the name.
        best = ""
        for size in range(min(len(words), 4), 1 if family else 0, -1):
            for i in range(1, len(words) - size + 1):
                slug = "-".join(words[i:i + size])
                if slug in known and slug != "other" and len(slug) > len(best):
                    best = slug
            if best:
                break
        return best

    def document(self) -> dict:
        return {
            "version": self.version,
            "updated": self.updated or datetime.now().strftime("%Y-%m-%d"),
            "rates": {c: float(f"{self.rates[c]:.6g}") for c in CURRENCIES if c != "AED" and self.rates.get(c)},
            "cities": [{"slug": c, "name": CITY_NAMES[c], "nameEn": CITY_NAMES_EN[c]} for c in self.cities],
            "sites": [{"key": k, "name": SITES[k].name, "country": SITES[k].country, "countryEn": SITES[k].country_en,
                       "currency": SITES[k].currency} for k in self.sites],
            "brands": [{"slug": b.slug, "name": b.name, "default": b.default,
                        "models": [{"slug": s, "name": n} for s, n in b.models.items()]}
                       for b in self.brands.values()],
        }

    def save(self) -> bool:
        doc = self.document()
        shape = self._shape(doc)
        if shape == self._saved:
            return False
        listed = self._shape({**doc, "rates": None})
        if listed != self._listed or not self.updated:
            self._listed, self.updated = listed, datetime.now().strftime("%Y-%m-%d")
        self.version += 1
        doc.update(version=self.version, updated=self.updated)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)
        self._saved = shape
        log.info("catalog of brands and models saved, version %d", self.version)
        return True
