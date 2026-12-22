"""Messages about cars for Telegram. Optional: used only if a bot token and a chat id are set in .env."""
import asyncio
import html
import io
import json
import logging
import re
from datetime import datetime
from urllib.parse import urlsplit

import httpx
from PIL import Image

from carbot.i18n import seller as seller_text, t
from carbot.money import amount, from_aed
from carbot.parser import Car
from carbot.sites import DUBIZZLE, MOBILEDE, NEIGHBOURS, site_of
from carbot.sources import BROWSER_UA

log = logging.getLogger(__name__)

TITLE_LIMIT = 200
FIELD_LIMIT = 120
PHOTO_SIDE = 1600
RETRY_AFTER_MAX = 30
CHAT_GAP = 0.2
TIMEOUT = httpx.Timeout(60, connect=10)  # photos may take a while
TEXT_TIMEOUT = httpx.Timeout(20, connect=10)
# Words in an error 400 that say something is wrong with the chat. Any other error 400 is about the message itself
CHAT_PROBLEM = re.compile(r"chat|right|peer|topic|user", re.I)
MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def money(value: int | None, currency: str = "AED", rates: dict | None = None, lang: str = "ru") -> str:
    """Price in dirhams -> text in the chosen currency."""
    if not value:
        return t(lang, "no_price")
    return amount(from_aed(value, currency, rates), currency)


def _price_line(car: Car, old_price: int | None, currency: str, rates: dict | None, lang: str) -> str:
    if car.currency == "AED":
        aside = f" ({money(car.price)})" if currency != "AED" and car.price else ""
        if old_price:
            return (f"💰 <s>{money(old_price, currency, rates, lang)}</s> → "
                    f"<b>{money(car.price, currency, rates, lang)}</b>{aside}")
        return f"💰 <b>{money(car.price, currency, rates, lang)}</b>{aside}"
    # Another currency: first the price on the site, then roughly the same in the chosen currency
    if not car.price:
        return f"💰 <b>{t(lang, 'no_price')}</b>"
    own = amount(car.price, car.currency)
    rough = f" (≈ {money(car.aed, currency, rates, lang)})" if car.aed and currency != car.currency else ""
    if old_price:
        return f"💰 <s>{amount(old_price, car.currency)}</s> → <b>{own}</b>{rough}"
    return f"💰 <b>{own}</b>{rough}"


def _when(created_at: int, lang: str) -> str:
    """Local time of this computer."""
    moment = datetime.fromtimestamp(created_at)
    if lang == "en":  # month names do not depend on the system locale
        return f"{moment.day} {MONTHS_EN[moment.month - 1]} {moment.year} {moment:%H:%M}"
    return moment.strftime("%d.%m.%Y %H:%M")


def caption(car: Car, event: str, old_price: int | None = None, currency: str = "AED",
            rates: dict | None = None, lang: str = "ru") -> str:
    """Text of the message. event is new, price_drop or latest."""
    e = html.escape
    site = site_of(car.site)
    head = f"<b>{e(t(lang, f'mark_{event}'))}</b>" + ("" if car.site == DUBIZZLE else f" · {site.flag} {e(site.name)}")
    lines = [head, f"<b>{e((car.title or (car.make + ' ' + car.model))[:TITLE_LIMIT])}</b>", ""]
    lines.append(_price_line(car, old_price, currency, rates, lang))
    facts = [x for x in (
        f"{car.make} {car.model}".strip(),
        str(car.year) if car.year else "",
        t(lang, "km", km=f"{car.km:,}".replace(",", " ")) if car.km is not None else "",
        car.specs[:FIELD_LIMIT],
    ) if x]
    if facts:
        lines.append("🚗 " + e(" · ".join(facts)))
    if car.seller:
        lines.append("👤 " + e(seller_text(car.seller, lang)[:FIELD_LIMIT]))
    country, where = site.country_in(lang), car.location
    foreign = re.fullmatch(r"(?:(.*), )?([A-Z]{2})", where or "") if car.site == MOBILEDE else None
    if foreign:  # a dealer from another country: "Heerlen, NL" -> "Netherlands, Heerlen"
        code = foreign.group(2)
        country, where = NEIGHBOURS[code][lang == "en"] if code in NEIGHBOURS else code, foreign.group(1) or ""
    place = car.location if car.site == DUBIZZLE else ", ".join(x for x in (country, where) if x)
    if place:
        lines.append("📍 " + e(place[:FIELD_LIMIT]))
    if car.created_at:
        lines.append(t(lang, "posted", when=_when(car.created_at, lang)))
    name = site.name if car.site != DUBIZZLE else "dubizzle"
    lines += ["", f'<a href="{e(car.url, quote=True)}">{e(t(lang, "open_on", site=name))}</a>']
    return "\n".join(lines)


def plain(text: str) -> str:
    """The same text for the console, without tags."""
    link = re.sub(r'<a href="([^"]*)">([^<]*)</a>', r"\2: \1", text)
    return html.unescape(re.sub(r"</?[bs]>", "", link))


class TelegramError(Exception):
    def __init__(self, method: str, code: int | None, description: str):
        super().__init__(f"{method}: {description}")
        self.code, self.description = code, description


def bad_message(err: BaseException) -> bool:
    """Telegram will never take this message, there is no sense in sending it again."""
    return isinstance(err, TelegramError) and err.code == 400 and not CHAT_PROBLEM.search(err.description)


class Telegram:
    def __init__(self, token: str, photos: int = 4, proxy: str | None = None):
        self._token = token
        self.api = f"https://api.telegram.org/bot{token}"
        self.photos = photos
        self.rejected = False  # nobody got the last car and sending it again will not help
        self.http = httpx.AsyncClient(timeout=TIMEOUT, proxy=proxy or None)

    def describe(self, err: BaseException) -> str:
        """Error for the log, without the token."""
        text = f"{type(err).__name__}: {err}" if str(err) else type(err).__name__
        return text.replace(self._token, "***") if self._token else text

    async def _call(self, method: str, data: dict, files: dict | None = None, retry: bool = True) -> dict:
        if files:
            form = {k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for k, v in data.items()}
            r = await self.http.post(f"{self.api}/{method}", data=form, files=files)
        else:
            r = await self.http.post(f"{self.api}/{method}", json=data, timeout=TEXT_TIMEOUT)
        try:
            body = r.json()
        except ValueError:
            raise TelegramError(method, r.status_code, f"HTTP {r.status_code}") from None
        if not isinstance(body, dict) or not body.get("ok"):
            body = body if isinstance(body, dict) else {}
            wait = (body.get("parameters") or {}).get("retry_after")
            if retry and body.get("error_code") == 429 and isinstance(wait, (int, float)):
                await asyncio.sleep(min(float(wait), RETRY_AFTER_MAX) + 0.5)
                return await self._call(method, data, files, retry=False)
            raise TelegramError(method, body.get("error_code") or r.status_code,
                                str(body.get("description") or f"HTTP {r.status_code}"))
        return body

    async def me(self) -> dict:
        return (await self._call("getMe", {}))["result"]

    async def _jpeg(self, url: str, referer: str = "") -> bytes | None:
        headers = {"User-Agent": BROWSER_UA}
        if referer:
            headers["Referer"] = referer
        try:
            r = await self.http.get(url, timeout=30, headers=headers)
            r.raise_for_status()
            with Image.open(io.BytesIO(r.content)) as img:
                img = img.convert("RGB")
                img.thumbnail((PHOTO_SIDE, PHOTO_SIDE))
                out = io.BytesIO()
                img.save(out, "JPEG", quality=88)
                return out.getvalue()
        except Exception as e:
            log.info("photo %s was not loaded: %s", url, e)
            return None

    async def _post(self, chat: int | str, text: str, files: dict) -> None:
        try:
            if len(files) > 1:
                media = [{"type": "photo", "media": f"attach://{name}"} for name in files]
                media[0].update(caption=text, parse_mode="HTML")
                await self._call("sendMediaGroup", {"chat_id": chat, "media": media}, files)
                return
            if files:
                await self._call("sendPhoto", {"chat_id": chat, "caption": text, "parse_mode": "HTML"},
                                 {"photo": next(iter(files.values()))})
                return
        except Exception as e:
            log.warning("photos were not sent to %s (%s), sending text only", chat, self.describe(e))
        await self._call("sendMessage", {"chat_id": chat, "text": text, "parse_mode": "HTML"})

    async def files(self, car: Car) -> dict:
        parts = urlsplit(car.url or "")
        referer = f"{parts.scheme}://{parts.netloc}/" if parts.scheme and parts.netloc else ""
        photos = [p for p in await asyncio.gather(*(self._jpeg(u, referer) for u in car.photos[:self.photos])) if p]
        return {f"p{i}": (f"p{i}.jpg", data, "image/jpeg") for i, data in enumerate(photos)}

    async def send(self, car: Car, text: str, chats: list) -> int:
        """Sends the car with photos to every chat. Returns how many chats got it."""
        files = await self.files(car)
        delivered, errors = 0, []
        for i, chat in enumerate(chats):
            if i:
                await asyncio.sleep(CHAT_GAP)
            try:
                await self._post(chat, text, files)
                delivered += 1
            except Exception as e:
                errors.append(e)
                log.warning("not delivered to %s: %s", chat, self.describe(e))
        self.rejected = not delivered and bool(errors) and all(map(bad_message, errors))
        return delivered

    async def notice(self, text: str, chats: list) -> int:
        """Sends a plain service message. Returns how many chats got it."""
        delivered = 0
        for chat in chats:
            try:
                await self._call("sendMessage", {"chat_id": chat, "text": text})
                delivered += 1
            except Exception as e:
                log.warning("notice was not delivered to %s: %s", chat, self.describe(e))
        return delivered

    async def close(self) -> None:
        await self.http.aclose()
