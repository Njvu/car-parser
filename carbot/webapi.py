"""Web server of the app: static files from webapp/ and a small JSON API.

There is no login, so the server is made for this computer only. It listens on 127.0.0.1, answers only to the names
localhost and 127.0.0.1 (a page of another site cannot reach it through its own domain) and accepts changes only from
its own pages.

  GET  /              files of the app
  GET  /catalog.json  brands, models, sites, exchange rates
  GET  /api/me        settings, number of matching lots, whether Telegram is set up
  POST /api/prefs     save the settings
  GET  /api/auctions  lots that match the auction filter, the nearest sale first
  POST /api/auc       save only the auction filter: {"auc": {...}}
  POST /api/last      send the latest car of every brand to Telegram (?lang=ru|en for the answer)
"""
import asyncio
import json
import logging
import time
from collections import Counter
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qs, unquote

from carbot.auctions import lot_state, source_name
from carbot.i18n import LANGS, lang_of, t
from carbot.prefs import PAYLOAD_MAX, Prefs, PrefsError, auction_filter, lot_matches, summary, to_wire
from carbot.user import User

log = logging.getLogger(__name__)

HOST = "127.0.0.1"
BODY_MAX = 32768  # the settings take up to PAYLOAD_MAX
HEAD_MAX = 65536  # browsers send cookies of every local site, there may be a lot of them
IO_TIMEOUT = 10
REOPEN_PAUSE = 5  # seconds between tries to open the port again
CLOSE_TIMEOUT = 1  # browsers keep idle connections open, do not wait for them when the program stops
AUCTIONS_MAX = 500  # lots in one answer
JSON_TYPE = "application/json; charset=utf-8"
MIME = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".json": JSON_TYPE, ".svg": "image/svg+xml",
}
REASONS = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
           411: "Length Required", 413: "Payload Too Large", 415: "Unsupported Media Type", 429: "Too Many Requests",
           431: "Request Header Fields Too Large", 500: "Internal Server Error"}
SAFE_HEADERS = ("X-Content-Type-Options: nosniff\r\n"
                "X-Frame-Options: DENY\r\n"
                "Content-Security-Policy: frame-ancestors 'none'\r\n"
                "Cross-Origin-Resource-Policy: same-origin\r\n"
                "Referrer-Policy: same-origin\r\n")


class Reply(NamedTuple):
    status: int
    body: bytes
    kind: str = JSON_TYPE


def answer(status: int, data: dict) -> Reply:
    return Reply(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))


def state_counts(lots: list[tuple[str, dict]], picked=frozenset()) -> list[dict]:
    """[(state, lot)] -> [{"code": "CA", "count": 12}, ...], the biggest first. Chosen states without lots go to the
    end with a zero, so that they can be switched off."""
    counts = Counter(state for state, _ in lots if state)
    out = [{"code": code, "count": n} for code, n in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]
    return out + [{"code": code, "count": 0} for code in sorted(picked) if code not in counts]


class WebApi:
    def __init__(self, user: User, root: Path, port: int = 8080, clock=time.time):
        self.user, self.root, self.port, self._clock = user, root.resolve(), port, clock
        self.server: asyncio.base_events.Server | None = None
        self.broken = False  # the listening socket is closed, see reopen
        self.reopening: asyncio.Task | None = None

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.port}"

    # ---------- who may ask ----------

    def refusal(self, method: str, headers: dict[str, str]) -> Reply | None:
        """Answer for a request that did not come from the app itself, None if everything is fine."""
        host = headers.get("host", "").lower()
        names = {f"{name}:{self.port}" for name in (HOST, "localhost")}
        if self.port == 80:
            names |= {HOST, "localhost"}
        if host not in names:
            return answer(403, {"error": "host"})
        if method in ("GET", "HEAD"):
            return None
        origin = headers.get("origin")
        if origin is not None and origin.lower() != f"http://{host}":
            return answer(403, {"error": "origin"})
        if headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
            return answer(403, {"error": "origin"})
        if method == "POST" and headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            return answer(415, {"error": "content_type"})
        return None

    async def handle(self, method: str, target: str, headers: dict[str, str], body: bytes = b"") -> Reply:
        """One request. Names of headers are in lower case."""
        refused = self.refusal(method, headers)
        if refused:
            return refused
        path, _, query = target.partition("?")
        if path.startswith("/api/"):
            return await self.api(method, path, query, headers, body)
        if method not in ("GET", "HEAD"):
            return answer(405, {"error": "method"})
        if path == "/catalog.json":
            return answer(200, {**self.user.catalog.document(), "auctions": self.sources()})
        return self.file(path)

    # ---------- files ----------

    def file(self, path: str) -> Reply:
        """A file of the app. Anything outside webapp/, hidden files and unknown types are not found."""
        name = unquote(path).lstrip("/") or "index.html"
        parts = name.split("/")
        kind = MIME.get(Path(parts[-1]).suffix.lower())
        if kind and not any(p.startswith(".") or not p for p in parts) and not set(name) & set('\\:\0'):
            try:
                file = (self.root / name).resolve()
                if file.is_relative_to(self.root) and file.is_file():
                    return Reply(200, file.read_bytes(), kind)
            except (OSError, ValueError):
                pass
        return answer(404, {"error": "not_found"})

    # ---------- API ----------

    def sources(self) -> list[dict]:
        """Auctions that are switched on in .env."""
        return [{"key": key, "name": source_name(key)} for key in self.user.auctions]

    def wire(self, prefs: Prefs) -> dict:
        """Settings for the app, without auctions that are off in .env."""
        out = to_wire(prefs)
        out["auc"]["src"] = [key for key in out["auc"]["src"] if key in self.user.auctions]
        return out

    def lot_filter(self, prefs: Prefs, now: float, states: bool = True) -> dict:
        """Auction filter -> arguments of Store.active_lots and count_lots. states=False ignores the chosen states."""
        auc, catalog, cache = auction_filter(prefs), self.user.catalog, {}
        if not states:
            auc = replace(auc, states=frozenset())
        return {"brands": list(auc.brands), "sources": [k for k in self.user.auctions if k in auc.sources],
                "keep": lambda lot: lot_matches(auc, lot, catalog, cache, now)}

    def auction_count(self, prefs: Prefs) -> int:
        """Number on the "Auctions" tab. An error of the database is not a reason to refuse the whole answer."""
        now = self._clock()
        try:
            return self.user.store.count_lots(now=now, **self.lot_filter(prefs, now))
        except Exception as e:
            log.warning("app: cannot count the lots: %s", e)
            return 0

    def me(self, headers: dict[str, str]) -> Reply:
        accepted = headers.get("accept-language", "").split(",")[0].split(";")[0]
        if accepted.strip(" *"):
            self.user.greet(lang_of(accepted))
        prefs = self.user.prefs()
        return answer(200, {"prefs": self.wire(prefs), "auctions": self.auction_count(prefs),
                            "telegram": self.user.telegram})

    def auctions(self) -> Reply:
        """Lots for everything but the states come from the database once: they give the list of states to choose
        from, then the chosen states are applied."""
        prefs, now = self.user.prefs(), self._clock()
        picked = auction_filter(prefs).states
        lots = [(lot_state(lot.get("location")), lot)
                for lot in self.user.store.active_lots(now=now, **self.lot_filter(prefs, now, states=False))]
        matched = [lot for state, lot in lots if not picked or state in picked]
        items = [{**lot, "sourceName": source_name(lot["source"])} for lot in matched[:AUCTIONS_MAX]]
        # next is the time of the next try if the auction did not answer, otherwise 0
        down = self.user.auction_down
        sources = [{**x, "failed": x["key"] in down, "next": round(down.get(x["key"], 0))} for x in self.sources()]
        return answer(200, {"items": items, "count": len(matched), "sources": sources,
                            "states": state_counts(lots, picked)})

    def save_prefs(self, body: bytes) -> Reply:
        user = self.user
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            return answer(400, {"error": "prefs", "message": t(user.prefs().lang, "err_utf8")})
        try:
            prefs = user.save(text)
        except PrefsError as e:
            return answer(400, {"error": "prefs", "message": e.text(user.error_lang(text))})
        log.info("settings saved")
        return answer(200, {"ok": True, "prefs": self.wire(prefs), "summary": "\n".join(summary(prefs, user.catalog))})

    def save_auctions(self, body: bytes) -> Reply:
        lang = self.user.prefs().lang
        try:
            if len(body) > PAYLOAD_MAX:
                raise PrefsError("err_too_big")
            try:
                raw = json.loads(body.decode("utf-8"))
            except UnicodeDecodeError:
                raise PrefsError("err_utf8") from None
            except (ValueError, RecursionError):
                raise PrefsError("err_garbled") from None
            if not isinstance(raw, dict) or not isinstance(raw.get("auc"), dict):
                raise PrefsError("err_auc")
            prefs = self.user.save_auctions(raw["auc"])
        except PrefsError as e:
            return answer(400, {"error": "prefs", "message": e.text(lang)})
        log.info("auction filter saved")
        return answer(200, {"ok": True, "prefs": self.wire(prefs), "auctions": self.auction_count(prefs)})

    def last(self, query: str) -> Reply:
        # The language of the screen may differ from the saved one: explain in the one you see
        lang = next((x for x in parse_qs(query).get("lang", []) if x in LANGS), self.user.prefs().lang)
        cars, problem = self.user.pick_last()
        if not cars:
            return answer(429 if problem == "last_too_often" else 200, {"sent": 0, "message": t(lang, problem)})
        self.user.send_last_later(cars)
        return answer(200, {"sent": len(cars)})

    async def api(self, method: str, path: str, query: str, headers: dict[str, str], body: bytes) -> Reply:
        routes = {
            "/api/me": ("GET", lambda: self.me(headers)),
            "/api/auctions": ("GET", self.auctions),
            "/api/prefs": ("POST", lambda: self.save_prefs(body)),
            "/api/auc": ("POST", lambda: self.save_auctions(body)),
            "/api/last": ("POST", lambda: self.last(query)),
        }
        if path not in routes:
            return answer(404, {"error": "not_found"})
        allowed, action = routes[path]
        return action() if method == allowed else answer(405, {"error": "method"})

    # ---------- HTTP ----------

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._serve, HOST, self.port, limit=HEAD_MAX)
        self.port = self.server.sockets[0].getsockname()[1]

    def reopen(self) -> None:
        """Opens the port again. On Windows a connection that was reset too early closes the listening socket."""
        self.broken = True
        if self.server and not self.reopening:
            self.reopening = asyncio.get_running_loop().create_task(self._reopen())

    async def _reopen(self) -> None:
        while self.broken:
            self.broken = False
            self.server.close()
            try:
                await self.start()
                log.info("app: the connection was restarted, %s works again", self.url)
            except OSError as e:
                self.broken = True
                log.warning("app: cannot open port %d again (%s), next try in %d s", self.port, e.strerror or e,
                            REOPEN_PAUSE)
                await asyncio.sleep(REOPEN_PAUSE)
        self.reopening = None

    async def close(self) -> None:
        if self.reopening:
            self.reopening.cancel()
        if self.server:
            self.server.close()
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.server.wait_closed(), CLOSE_TIMEOUT)
            self.server = None

    async def _read(self, reader: asyncio.StreamReader) -> tuple[str, Reply]:
        """One request from the socket -> its method and the reply."""
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), IO_TIMEOUT)
        lines = head.decode("latin-1").split("\r\n")
        method, target, _ = lines[0].split(" ", 2)
        headers: dict[str, str] = {}
        for line in lines[1:]:
            name, sep, value = line.partition(":")
            if sep:
                headers[name.strip().lower()] = value.strip()
        length = headers.get("content-length") or "0"
        if not target.startswith("/") or not (length.isascii() and length.isdigit()):
            return method, answer(400, {"error": "bad_request"})
        if "transfer-encoding" in headers:
            return method, answer(411, {"error": "length"})
        if int(length) > BODY_MAX:
            return method, answer(413, {"error": "too_large"})
        body = await asyncio.wait_for(reader.readexactly(int(length)), IO_TIMEOUT) if int(length) else b""
        return method, await self.handle(method, target, headers, body)

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        method = ""
        try:
            method, reply = await self._read(reader)
        except asyncio.LimitOverrunError:
            reply = answer(431, {"error": "too_large"})
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, ValueError):
            reply = answer(400, {"error": "bad_request"})
        except OSError:  # the browser has closed the connection
            writer.close()
            return
        except Exception:
            log.exception("app: error while answering a request")
            reply = answer(500, {"error": "internal"})
        head = (f"HTTP/1.1 {reply.status} {REASONS[reply.status]}\r\n"
                f"Content-Type: {reply.kind}\r\n"
                f"Content-Length: {len(reply.body)}\r\n"
                f"Cache-Control: {'no-store' if reply.kind == JSON_TYPE else 'no-cache'}\r\n"
                f"{SAFE_HEADERS}Connection: close\r\n\r\n").encode("ascii")
        try:
            writer.write(head + (b"" if method == "HEAD" else reply.body))
            await asyncio.wait_for(writer.drain(), IO_TIMEOUT)
        except Exception:
            pass
        finally:
            writer.close()
