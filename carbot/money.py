"""Exchange rates to the dirham. Price filters are stored in AED, every site has its own currency."""
import json
import logging
import math
import re
import time

import httpx

from carbot.sources import describe

log = logging.getLogger(__name__)

USD_RATE = 3.6725  # the dirham is pegged to the dollar
ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
REFRESH_SEC = 6 * 3600
# AED per unit, used until the rates of the European Central Bank are loaded
FALLBACK = {"AED": 1.0, "USD": USD_RATE, "EUR": 4.25, "CAD": 2.65, "JPY": 0.0245, "KRW": 0.0026}
SYMBOLS = {"USD": "$", "EUR": "€", "CAD": "C$", "JPY": "¥", "KRW": "₩"}
# Currencies you can choose in the app, in the same order
CURRENCIES = ("AED", "USD", "KRW", "JPY", "CAD")
ECB_RATE = re.compile(r"currency=['\"]([A-Z]{3})['\"]\s+rate=['\"]([0-9.]+)['\"]")
META_KEY = "rates"


def parse_ecb(xml: str) -> dict[str, float]:
    """Daily file of the ECB (units per euro) -> AED per unit of every currency."""
    per_eur = {code: float(value) for code, value in ECB_RATE.findall(xml or "") if float(value) > 0}
    if "USD" not in per_eur:
        raise ValueError("no dollar rate in the ECB file")
    aed_per_eur = per_eur["USD"] * USD_RATE
    out = {"AED": 1.0, "USD": USD_RATE, "EUR": aed_per_eur}
    for code in ("CAD", "JPY", "KRW"):
        if code in per_eur:
            out[code] = aed_per_eur / per_eur[code]
    return out


class Rates:
    def __init__(self, store=None, fetch=None, clock=time.time):
        self.store, self.clock = store, clock
        self._fetch = fetch or self._ecb
        self.aed = dict(FALLBACK)
        self.updated = 0.0
        saved = store.get_meta(META_KEY) if store else None
        try:
            data = json.loads(saved) if saved else {}
            self._apply(data.get("aed") or {})
            self.updated = float(data.get("at") or 0)
        except (ValueError, TypeError, AttributeError):
            pass

    def _apply(self, rates: dict) -> None:
        for code, value in rates.items():
            if code in FALLBACK and isinstance(value, (int, float)) and value > 0:
                self.aed[code] = float(value)

    @staticmethod
    async def _ecb() -> str:
        async with httpx.AsyncClient(timeout=20) as http:
            r = await http.get(ECB_URL)
            r.raise_for_status()
            return r.text

    async def refresh(self, force: bool = False) -> bool:
        if not force and self.clock() - self.updated < REFRESH_SEC:
            return False
        try:
            rates = parse_ecb(await self._fetch())
        except Exception as e:
            log.warning("exchange rates were not updated (%s), using the previous ones", describe(e))
            self.updated = self.clock() - REFRESH_SEC + 1800  # try again in half an hour
            return False
        self._apply(rates)
        self.updated = self.clock()
        if self.store:
            self.store.set_meta(META_KEY, json.dumps({"aed": self.aed, "at": self.updated}))
        return True

    def to_aed(self, amount: int | None, currency: str) -> int | None:
        if amount is None:
            return None
        rate = self.aed.get(currency)
        return round(amount * rate) if rate else None


def step(rate: float) -> int:
    """Rounding step for prices converted from dirhams: hundreds or thousands for the won and the yen, 1 for the rest.
    Without it 100 000 000 ₩ typed in the app would come back as 99 999 280 ₩."""
    return 10 ** max(0, math.ceil(math.log10(1 / rate))) if 0 < rate < 1 else 1


def from_aed(aed: int, currency: str, rates: dict | None = None, nice: bool = False) -> int:
    rate = (rates or FALLBACK).get(currency) or FALLBACK.get(currency) or 1.0
    unit = step(rate) if nice else 1
    return round(aed / rate / unit) * unit


def amount(value: int, currency: str) -> str:
    text = f"{value:,}".replace(",", " ")
    if currency == "AED":
        return f"{text} AED"
    symbol = SYMBOLS.get(currency, currency + " ")
    return f"{symbol}{text}" if currency in ("USD", "CAD") else f"{text} {symbol}"
