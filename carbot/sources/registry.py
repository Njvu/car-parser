"""Site key -> its parser. A module is imported only when the site is switched on in SITES."""
from importlib import import_module

from carbot.sources import Source

MODULES = {
    "encar": ("carbot.sources.encar", "Encar"),
    "carsensor": ("carbot.sources.carsensor", "Carsensor"),
    "autotrader": ("carbot.sources.autotrader", "AutoTrader"),
    "mobilede": ("carbot.sources.mobilede", "MobileDe"),
}


def make_source(key: str, proxy: str | None = None) -> Source:
    if key not in MODULES:
        raise ValueError(f"site {key!r} is not supported")
    module, name = MODULES[key]
    return getattr(import_module(module), name)(proxy)
