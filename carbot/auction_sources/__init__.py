"""Auctions, one module per site. To add one: write a class like Copart here and list it in AUCTION_SOURCES
(carbot/auctions.py). This file has small helpers that all of them use."""
import re

from carbot.sources import SourceError

MILE = 1.609344  # km in a mile


class WallError(SourceError):
    """The site shows a check for robots instead of data. We do not try to get around it: the pass stops and the next
    one comes later."""


def miles_to_km(miles) -> int | None:
    """Miles -> km. None for zero, an empty value or garbage."""
    try:
        value = float(miles)
    except (TypeError, ValueError):
        return None
    return round(value * MILE) if value > 0 else None


def whole(value) -> int | None:
    """Price or bid -> integer. None for zero, an empty value or garbage."""
    try:
        number = float(str(value).replace(",", "").replace("$", "").strip())
    except (TypeError, ValueError):
        return None
    return round(number) if number > 0 else None


def nice(text: str) -> str:
    """Model name in capitals -> normal spelling: "CARRERA 4S/CARRERA S" -> "Carrera 4S/Carrera S".
    Words with digits (SF90, GT3) and short ones (GT, AMG) stay in capitals."""
    def word(m: re.Match) -> str:
        w = m.group(0)
        if any(ch.isdigit() for ch in w) or len(w) <= 3:
            return w.upper()
        return w.capitalize()
    return re.sub(r"[A-Za-z0-9]+", word, re.sub(r"\s+", " ", text or "").strip())


def place(text: str) -> str:
    """"FT. PIERCE" -> "Ft. Pierce", for cities and damage."""
    return re.sub(r"\s+", " ", text or "").strip().title()
