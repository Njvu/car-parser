"""The person who runs the program: their settings and the "Send latest" button of the app."""
import asyncio
import json
import logging
import time
from dataclasses import replace

from carbot.auctions import AUCTION_SOURCES
from carbot.catalog import Catalog
from carbot.i18n import LANGS, system_lang, t
from carbot.parser import Car
from carbot.prefs import (PAYLOAD_MAX, Prefs, auction_filter, default_prefs, dump, load, parse_payload, parse_prefs,
                          to_wire)
from carbot.sites import DUBIZZLE, latest_key
from carbot.store import Store
from carbot.telegram import Telegram, caption

log = logging.getLogger(__name__)

PREFS_KEY = "prefs"
LANG_KEY = "lang"
KEEP = ("lang", "auc")  # not sent by the app: keep what was saved
LAST_TOTAL = 10
LAST_COOLDOWN = 30
LAST_GAP = 1.5  # seconds between messages, Telegram limits their rate


class User:
    def __init__(self, store: Store, catalog: Catalog, latest: dict[str, list[Car]] | None = None,
                 tg: Telegram | None = None, chats: list[str] | None = None, auctions: list[str] | None = None):
        """auctions are the keys switched on in .env, None means all."""
        self.store, self.catalog, self.tg, self.chats = store, catalog, tg, list(chats or [])
        self.auctions = [k for k in AUCTION_SOURCES if auctions is None or k in auctions]
        self.auction_down: dict[str, float] = {}  # auctions that did not answer -> time of the next try
        self.latest = latest if latest is not None else {}
        self.saved = store.get_meta(PREFS_KEY)
        self.guess = store.get_meta(LANG_KEY) or system_lang()  # until a language is chosen in the app
        self.last_at = float("-inf")
        self.sending: set[asyncio.Task] = set()

    @property
    def telegram(self) -> bool:
        return bool(self.tg and self.chats)

    # ---------- settings ----------

    def prefs(self) -> Prefs:
        return load(self.saved, self.catalog) if self.saved else default_prefs(self.catalog, self.guess)

    def greet(self, lang: str) -> None:
        """Remembers the language of the browser. It is used until the settings are saved for the first time."""
        if not self.saved and lang in LANGS and lang != self.guess:
            self.guess = lang
            self.store.set_meta(LANG_KEY, lang)

    def _keep(self, prefs: Prefs) -> Prefs:
        # The app does not show auctions that are off in .env, their place in the filter stays as it was
        hidden = auction_filter(self.prefs()).sources - set(self.auctions)
        if hidden and prefs.auc:
            prefs = replace(prefs, auc=replace(prefs.auc, sources=prefs.auc.sources | hidden))
        text = dump(prefs)
        self.store.set_meta(PREFS_KEY, text)
        self.saved = text
        return prefs

    def save(self, payload: str) -> Prefs:
        """Checks and saves the settings. PrefsError if something is wrong, then nothing changes."""
        return self._keep(parse_payload(self._complete(payload), self.catalog))

    def save_auctions(self, auc) -> Prefs:
        """Saves only the auction filter."""
        return self._keep(parse_prefs({**to_wire(self.prefs()), "auc": auc}, self.catalog))

    def _complete(self, payload: str) -> str:
        if len(payload.encode("utf-8")) > PAYLOAD_MAX:
            return payload  # parse_payload will refuse it
        try:
            raw = json.loads(payload)
        except (ValueError, RecursionError):
            return payload
        if not isinstance(raw, dict) or all(key in raw for key in KEEP):
            return payload
        current = to_wire(self.prefs())
        for key in KEEP:
            raw.setdefault(key, current[key])
        return json.dumps(raw, ensure_ascii=False, separators=(",", ":"))

    def error_lang(self, payload: str) -> str:
        """Language for an error message: the one from the new settings, otherwise the saved one."""
        try:
            raw = json.loads(payload)
        except (TypeError, ValueError, RecursionError):
            raw = None
        if isinstance(raw, dict) and raw.get("lang") in LANGS:
            return raw["lang"]
        return self.prefs().lang

    # ---------- "Send latest" ----------

    def pick_last(self) -> tuple[list[Car], str]:
        """The latest car of every chosen brand, or an empty list and the key of the text that explains why."""
        prefs = self.prefs()
        if not self.telegram:
            return [], "last_no_telegram"
        now = time.monotonic()
        if now - self.last_at < LAST_COOLDOWN:
            return [], "last_too_often"

        def newest(brand: str) -> Car | None:
            pool = []
            for site in prefs.sites:
                cars = [c for c in self.latest.get(latest_key(site, brand), [])
                        if site != DUBIZZLE or prefs.city == "any" or c.city == prefs.city]
                if cars:
                    pool.append(cars[0])
            return max(pool, key=lambda c: c.created_at or 0) if pool else None

        picked = [car for car in map(newest, (b for b in prefs.mine if b in prefs.brands)) if car][:LAST_TOTAL]
        if not picked:
            return [], "last_nothing" if any(self.latest.values()) else "last_not_ready"
        self.last_at = now
        return picked, ""

    async def send_last(self, cars: list[Car]) -> int:
        delivered, prefs = 0, self.prefs()
        for i, car in enumerate(cars):
            if i:
                await asyncio.sleep(LAST_GAP)
            text = caption(car, "latest", None, prefs.currency, self.catalog.rates, prefs.lang)
            delivered += bool(await self.tg.send(car, text, self.chats))
        if delivered < len(cars):
            await self.tg.notice(t(prefs.lang, "last_partly", sent=delivered, total=len(cars)), self.chats)
        return delivered

    def send_last_later(self, cars: list[Car]) -> None:
        """Sends in the background, the app does not wait for it."""
        task = asyncio.create_task(self.send_last(cars))
        self.sending.add(task)
        task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task) -> None:
        self.sending.discard(task)
        if not task.cancelled() and task.exception():
            log.warning("latest cars were not sent: %s", self.tg.describe(task.exception()))
