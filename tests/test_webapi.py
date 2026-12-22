"""The local web server: who may talk to it, files of the app, settings."""
import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest
import pytest_asyncio

from carbot.main import WEBAPP
from carbot.prefs import PAYLOAD_MAX, default_prefs, to_wire
from carbot.user import User
from carbot.webapi import BODY_MAX, HOST, WebApi
from helpers import FakeTelegram, dumps

PORT = 8080
JSON = "application/json"
OWN = {"host": f"127.0.0.1:{PORT}"}
POST = {**OWN, "content-type": JSON, "origin": f"http://127.0.0.1:{PORT}"}


@pytest.fixture
def web(tmp_path):
    """A small copy of webapp/ next to files that must stay private."""
    root = tmp_path / "webapp"
    (root / "img").mkdir(parents=True)
    (root / "index.html").write_text("<title>Car Parser</title>", encoding="utf-8")
    (root / "app.js").write_text("let a = 1;", encoding="utf-8")
    (root / "img" / "car one.svg").write_text("<svg/>", encoding="utf-8")
    (root / "notes.txt").write_text("private", encoding="utf-8")
    (root / ".hidden.js").write_text("private", encoding="utf-8")
    (tmp_path / "secret.json").write_text('{"token": 1}', encoding="utf-8")
    (tmp_path / "webapp-old").mkdir()
    (tmp_path / "webapp-old" / "app.js").write_text("private", encoding="utf-8")
    return root


@pytest.fixture
def api(web, store, catalog, car, monkeypatch):
    async def nap(seconds):
        return None

    monkeypatch.setattr("carbot.user.asyncio.sleep", nap)
    latest = {"ferrari": [replace(car, id=1, city="dubai")], "bugatti": [replace(car, id=2, city="abudhabi")]}
    return WebApi(User(store, catalog, latest, FakeTelegram(), ["42"]), web, PORT)


async def call(api, method, target, body=None, **headers):
    data = body if isinstance(body, bytes) else dumps(body).encode() if body is not None else b""
    sent = {**(POST if method == "POST" else OWN), **{k.replace("_", "-"): v for k, v in headers.items()}}
    reply = await api.handle(method, target, {k: v for k, v in sent.items() if v is not None}, data)
    return reply.status, json.loads(reply.body)


# ---------- who may ask ----------

@pytest.mark.parametrize("host", ["", "evil.test", f"evil.test:{PORT}", "127.0.0.1", "localhost", "127.0.0.1:9999",
                                  f"127.0.0.1.evil.test:{PORT}", f"localhost.evil.test:{PORT}", f"0.0.0.0:{PORT}",
                                  f"192.168.1.5:{PORT}"])
@pytest.mark.asyncio
async def test_other_host_names_are_refused_everywhere(api, host):
    for target in ("/", "/app.js", "/catalog.json", "/api/me", "/api/auctions"):
        assert await call(api, "GET", target, host=host) == (403, {"error": "host"})
    assert await call(api, "POST", "/api/prefs", {"cur": "USD"}, host=host) == (403, {"error": "host"})
    assert api.user.saved is None


@pytest.mark.asyncio
async def test_both_names_of_this_computer_work(api):
    for host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}", f"LOCALHOST:{PORT}"):
        assert (await call(api, "GET", "/api/me", host=host))[0] == 200
        assert (await call(api, "POST", "/api/prefs", {"b": {}}, host=host, origin=f"http://{host}"))[0] == 200
    api.port = 80  # browsers leave out the default port
    assert (await call(api, "GET", "/api/me", host="localhost"))[0] == 200


@pytest.mark.parametrize("headers", [
    {"origin": "https://evil.test"}, {"origin": "null"}, {"origin": ""}, {"origin": f"https://127.0.0.1:{PORT}"},
    {"origin": "http://127.0.0.1:3000"}, {"origin": f"http://localhost:{PORT}"}, {"sec_fetch_site": "cross-site"},
    {"sec_fetch_site": "same-site"}, {"origin": None, "sec_fetch_site": "cross-site"}])
@pytest.mark.asyncio
async def test_other_pages_cannot_change_anything(api, headers):
    for target in ("/api/prefs", "/api/auc", "/api/last"):
        assert await call(api, "POST", target, {"cur": "USD"}, **headers) == (403, {"error": "origin"})
    assert api.user.saved is None and api.user.tg.sent == []


@pytest.mark.parametrize("kind", [None, "", "text/plain", "text/plain; application/json", "multipart/form-data",
                                  "application/x-www-form-urlencoded", "application/jsonp"])
@pytest.mark.asyncio
async def test_forms_and_plain_text_are_refused(api, kind):
    for target in ("/api/prefs", "/api/auc", "/api/last"):
        assert await call(api, "POST", target, {"cur": "USD"}, content_type=kind) == (415, {"error": "content_type"})
    assert api.user.saved is None


@pytest.mark.asyncio
async def test_a_request_without_origin_is_fine(api):
    assert (await call(api, "POST", "/api/prefs", {"cur": "USD"}, origin=None,
                       content_type="Application/JSON; charset=utf-8"))[0] == 200
    assert (await call(api, "POST", "/api/prefs", {"cur": "USD"}, sec_fetch_site="same-origin"))[0] == 200


# ---------- files ----------

def test_files_have_the_right_types(api):
    for target, kind, start in [("/", "text/html; charset=utf-8", b"<title>"), ("/index.html", "text/html", b"<title>"),
                                ("/app.js", "text/javascript; charset=utf-8", b"let a"),
                                ("/img/car%20one.svg", "image/svg+xml", b"<svg")]:
        reply = api.file(target)
        assert reply.status == 200 and reply.kind.startswith(kind) and reply.body.startswith(start), target


@pytest.mark.parametrize("target", [
    "/../secret.json", "/%2e%2e/secret.json", "/%2E%2E%2Fsecret.json", "/..%5csecret.json", "/..\\secret.json",
    "/img/../../secret.json", "/img/%2e%2e/%2e%2e/secret.json", "/../webapp-old/app.js", "//app.js/../../secret.json",
    "/C:/Windows/win.ini", "/C:%5cWindows%5cwin.ini", "/app.js%00.svg", "/app.js::$DATA", "/%252e%252e/secret.json",
    "/img", "/img/", "/notes.txt", "/.hidden.js", "/.env", "/missing.js", "/con.js", "/%ff.js", "/./app.js"])
def test_nothing_else_is_given_out(api, target):
    reply = api.file(target)
    assert reply.status == 404 and b"token" not in reply.body and b"private" not in reply.body


def test_link_that_leads_outside_is_not_followed(api, web):
    try:
        (web / "out.json").symlink_to(web.parent / "secret.json")
    except OSError:
        pytest.skip("no right to create links here")
    assert api.file("/out.json").status == 404


def test_the_real_app_is_served_whole(api):
    api.root = WEBAPP
    names = [p.relative_to(WEBAPP).as_posix() for p in WEBAPP.rglob("*") if p.is_file()]
    assert "index.html" in names and "app.js" in names
    for name in names:
        assert api.file(f"/{name}").status == 200, name


@pytest.mark.asyncio
async def test_catalog_is_live_and_the_file_of_the_app_is_not_touched(api, web):
    (web / "catalog.json").write_text("{}", encoding="utf-8")
    api.user.catalog.add_model("ferrari", "f80", "F80")
    api.user.catalog.save()
    status, doc = await call(api, "GET", "/catalog.json")
    assert status == 200 and {"slug": "f80", "name": "F80"} in doc["brands"][0]["models"]
    assert [s["key"] for s in doc["sites"]] == ["dubizzle", "encar", "mobilede"] and doc["rates"]["USD"] == 3.6725
    assert (web / "catalog.json").read_text(encoding="utf-8") == "{}"


@pytest.mark.asyncio
async def test_unknown_addresses_and_methods(api):
    assert (await call(api, "GET", "/api/other"))[0] == 404
    assert (await call(api, "POST", "/api/other", {}))[0] == 404
    for method, target in [("POST", "/api/me"), ("POST", "/api/auctions"), ("GET", "/api/prefs"), ("GET", "/api/auc"),
                           ("GET", "/api/last"), ("DELETE", "/api/prefs"), ("PUT", "/"), ("OPTIONS", "/api/prefs")]:
        assert (await call(api, method, target, origin=None))[0] == 405, (method, target)


# ---------- settings ----------

@pytest.mark.asyncio
async def test_settings_need_no_login(api):
    status, me = await call(api, "GET", "/api/me")
    assert status == 200 and me == {"prefs": to_wire(default_prefs(api.user.catalog)), "auctions": 0, "telegram": True}

    prefs = {"v": 1, "cur": "USD", "b": {"ferrari": {"only": ["roma"]}}, "city": "dubai", "pmax": 3_672_500}
    status, answer = await call(api, "POST", "/api/prefs", prefs)
    assert status == 200 and answer["ok"] is True and answer["prefs"]["cur"] == "USD"
    assert isinstance(answer["summary"], str) and "цена до $1 000 000" in answer["summary"]
    assert (await call(api, "GET", "/api/me"))[1]["prefs"] == answer["prefs"]
    again = User(api.user.store, api.user.catalog)  # after a restart
    assert to_wire(again.prefs()) == answer["prefs"]


@pytest.mark.asyncio
async def test_telegram_flag(api):
    api.user.chats = []
    assert (await call(api, "GET", "/api/me"))[1]["telegram"] is False
    status, answer = await call(api, "POST", "/api/last?lang=en")
    assert (status, answer["sent"]) == (200, 0) and "data/found.csv" in answer["message"]


@pytest.mark.asyncio
async def test_bad_settings_change_nothing(api):
    await call(api, "POST", "/api/prefs", {"cur": "USD", "lang": "en"})
    before = api.user.saved
    for bad, message in [(b"{", "unreadable"), (b"[]", "object"), (b"\xff", "not UTF-8"), (b"", "unreadable"),
                         ({"cur": "RUB"}, "cur: allowed values"), (b"[" * 30_000, "too large"),
                         (b"[" * 10_000, "unreadable"), ({"ymin": 1800}, "ymin: must be a whole number"),
                         ({"v": 2}, "unknown settings version")]:
        status, answer = await call(api, "POST", "/api/prefs", bad)
        assert status == 400 and answer["error"] == "prefs" and message in answer["message"], bad
    assert (await call(api, "POST", "/api/prefs", {"lang": "ru", "pmin": 5, "pmax": 1}))[1]["message"] == \
        "цена «от» больше цены «до»"  # in the language of the screen
    assert api.user.saved == before


@pytest.mark.asyncio
async def test_language_of_the_browser_is_used_until_the_settings_are_saved(api):
    async def lang(accept):
        return (await call(api, "GET", "/api/me", accept_language=accept))[1]["prefs"]["lang"]

    assert [await lang(x) for x in ("ru-RU,ru;q=0.9,en;q=0.8", "en-US,en;q=0.9", "uk", "de-DE", "*", None)] == \
        ["ru", "en", "ru", "en", "en", "en"]
    assert User(api.user.store, api.user.catalog).prefs().lang == "en" and api.user.saved is None
    await call(api, "POST", "/api/prefs", {"lang": "ru"})
    assert await lang("en-US") == "ru"


@pytest.mark.asyncio
async def test_send_latest_answers_at_once_and_explains_in_the_language_of_the_screen(api):
    assert await call(api, "POST", "/api/last") == (200, {"sent": 2})
    await asyncio.gather(*api.user.sending)
    assert api.user.tg.ids == [1, 2] and "Последнее на сайте" in api.user.tg.sent[0][2]
    ru, en = "Слишком часто. Повторите через полминуты.", "Too many requests. Try again in 30 seconds."
    for target, message in [("/api/last", ru), ("/api/last?lang=en", en), ("/api/last?lang=de", ru),
                            ("/api/last?x=1&lang=en", en), ("/api/last?lang=EN&lang=", ru)]:
        assert await call(api, "POST", target) == (429, {"sent": 0, "message": message})


# ---------- HTTP ----------

@pytest_asyncio.fixture
async def port(api):
    api.port = 0
    await api.start()
    yield api.port
    await api.close()


async def raw(port, head: str, body: bytes = b"") -> tuple[int, dict, bytes]:
    """Sends the bytes as they are. {host} in the text is the right Host header."""
    reader, writer = await asyncio.open_connection(HOST, port)
    writer.write(head.format(host=f"Host: {HOST}:{port}").replace("\n", "\r\n").encode() + body)
    await writer.drain()
    data = await reader.read()
    writer.close()
    top, _, rest = data.partition(b"\r\n\r\n")
    first, *lines = top.decode().split("\r\n")
    return int(first.split()[1]), {k.lower(): v for k, v in (line.split(": ", 1) for line in lines)}, rest


@pytest.mark.asyncio
async def test_pages_over_http(api, port):
    assert api.url == f"http://127.0.0.1:{port}" and api.server.sockets[0].getsockname()[0] == "127.0.0.1"
    status, headers, body = await raw(port, "GET / HTTP/1.1\n{host}\n\n")
    assert status == 200 and body == b"<title>Car Parser</title>" and headers["content-length"] == str(len(body))
    assert headers["x-content-type-options"] == "nosniff" and headers["x-frame-options"] == "DENY"
    assert not any(name.startswith("access-control") for name in headers) and "server" not in headers
    status, headers, body = await raw(port, "HEAD /app.js HTTP/1.1\n{host}\n\n")
    assert status == 200 and body == b"" and headers["content-length"] == "10"
    status, headers, body = await raw(port, "GET /../secret.json HTTP/1.1\n{host}\n\n")
    assert status == 404 and b"token" not in body


@pytest.mark.asyncio
async def test_requests_over_http(api, port):
    post = "POST /api/prefs HTTP/1.1\n{host}\nContent-Type: application/json\nContent-Length: %d\n\n"
    body = dumps({"cur": "KRW", "b": {"bugatti": "*"}}).encode()
    status, headers, answer = await raw(port, post % len(body), body)
    assert status == 200 and json.loads(answer)["prefs"]["b"] == {"bugatti": "*"}
    assert headers["cache-control"] == "no-store"

    assert BODY_MAX >= 2 * PAYLOAD_MAX  # large settings get a clear message and not a broken connection
    assert (await raw(port, post % PAYLOAD_MAX, body.ljust(PAYLOAD_MAX)))[0] == 200
    status, _, answer = await raw(port, post % (PAYLOAD_MAX + 1), body.ljust(PAYLOAD_MAX + 1))
    assert status == 400 and json.loads(answer)["message"] == "слишком большой набор настроек"
    assert (await raw(port, post % (BODY_MAX + 1)))[0] == 413

    for head, status in [("GET / HTTP/1.1\nHost: evil.test\n\n", 403), ("GET / HTTP/1.1\n\n", 403),
                         ("nonsense\n\n", 400), ("GET http://127.0.0.1/ HTTP/1.1\n{host}\n\n", 400),
                         ("POST /api/prefs HTTP/1.1\n{host}\nContent-Length: -1\n\n", 400),
                         ("POST /api/prefs HTTP/1.1\n{host}\nTransfer-Encoding: chunked\n\n", 411),
                         ("GET / HTTP/1.1\n{host}\nCookie: " + "x" * 70_000 + "\n\n", 431)]:
        assert (await raw(port, head))[0] == status, head[:60]


@pytest.mark.asyncio
async def test_error_inside_is_answered_and_hides_the_details(api, port, monkeypatch, caplog):
    monkeypatch.setattr(api.user.store, "active_lots", lambda *a, **k: 1 / 0)
    status, _, body = await raw(port, "GET /api/auctions HTTP/1.1\n{host}\n\n")
    assert status == 500 and json.loads(body) == {"error": "internal"} and "ZeroDivisionError" in caplog.text


@pytest.mark.asyncio
async def test_open_connection_does_not_hold_the_program_when_it_stops(api):
    api.port = 0
    await api.start()
    _, writer = await asyncio.open_connection(HOST, api.port)
    started = asyncio.get_running_loop().time()
    await api.close()
    assert asyncio.get_running_loop().time() - started < 5 and api.server is None
    writer.close()


def test_there_is_no_way_to_listen_on_the_network():
    source = Path(WEBAPP.parent, "carbot", "webapi.py").read_text(encoding="utf-8")
    assert HOST == "127.0.0.1" and "getenv" not in source and "0.0.0.0" not in source
