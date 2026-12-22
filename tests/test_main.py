"""Settings from .env, flags, start and stop of the program."""
import asyncio
import json
import os
import socket
import sys
from types import SimpleNamespace

import pytest

import carbot.main as main
from carbot.auctions import AUCTION_SOURCES
from carbot.browser import Dubizzle
from carbot.main import Runner, Settings
from carbot.sites import SITES
from carbot.telegram import TelegramError
from helpers import FakeSite, FakeTelegram, hit, page, rows


@pytest.fixture
def env(tmp_path, monkeypatch):
    """No settings of this computer. Returns a function that writes .env and reads it."""
    monkeypatch.setattr(main, "ROOT", tmp_path)
    monkeypatch.setattr(main, "has_screen", lambda: True)

    def read(text=None):
        monkeypatch.setattr(os, "environ", {})
        if text is not None:
            (tmp_path / ".env").write_text(text, encoding="utf-8")
        return Settings.from_env()

    return read


# ---------- .env ----------

def test_defaults_without_env_file(env):
    s = env()
    assert (s.token, s.chats, s.port, s.headless, s.proxy) == ("", [], 8080, False, None)
    assert s.sites == [key for key in SITES if key != "mobilede"] and s.auctions == list(AUCTION_SOURCES)
    assert s.brands[0] == "ferrari" and s.cities == ["dubai", "abudhabi"] and s.max_age_hours == 72
    assert s == Settings(sites=s.sites, auctions=s.auctions)


def test_example_file_means_the_defaults(env):
    example = (main.WEBAPP.parent / ".env.example").read_text(encoding="utf-8")
    assert env(example) == env() and env("\n".join(f"{line.split('=')[0]}=" for line in example.splitlines()
                                                   if line and not line.startswith("#"))) == env()


def test_everything_can_be_changed(env):
    s = env("TELEGRAM_BOT_TOKEN=1:a\nTELEGRAM_CHAT_ID= 42, @cars ,\nBRANDS=bmw, Audi,bmw\nCITIES=sharjah\n"
            "SITES=encar,autotrader\nAUCTIONS=iaai\nAPP_PORT=9000\nHEADLESS=yes\nPHOTOS=99\nFEED_INTERVAL_SEC=1\n"
            "PROXY=direct,http://u:p@a.test:1\nPROXY_ENCAR=http://b.test:2\nPROXY_IAAI=http://c.test:3\nSEND_EXISTING=1")
    assert (s.token, s.chats, s.brands, s.cities) == ("1:a", ["42", "@cars"], ["bmw", "audi"], ["sharjah"])
    assert (s.sites, s.auctions, s.port, s.headless) == (["encar", "autotrader"], ["iaai"], 9000, True)
    assert (s.photos, s.feed_interval, s.send_existing) == (10, 10, True)  # numbers are kept within limits
    assert s.site_proxies == {"encar": "http://b.test:2", "iaai": "http://c.test:3"}


@pytest.mark.parametrize("line, name", [
    ("BRANDS=Rolls Royce", "BRANDS"), ("CITIES=paris", "CITIES"), ("SITES=ebay", "SITES"), ("AUCTIONS=ebay", "AUCTIONS"),
    ("APP_PORT=http", "APP_PORT"), ("PHOTOS=many", "PHOTOS"), ("MAX_AGE_HOURS=nan", "MAX_AGE_HOURS"),
    ("PROXY=a.test", "PROXY"), ("PROXY_ROTATE_URL=a.test", "PROXY_ROTATE_URL"), ("SITES=mobilede", "BRIGHTDATA_API_KEY"),
    ("TELEGRAM_PROXY=socks5://h.test:1", "TELEGRAM_PROXY"), ("PROXY_ENCAR=h.test:1", "PROXY_ENCAR"),
    ("PROXY_IAAI=http://h.test", "PROXY_IAAI"), ("PROXY_COPART=http://[h:1", "PROXY_COPART")])
def test_mistakes_are_explained(env, line, name):
    with pytest.raises(ValueError, match=name):
        env(line)


@pytest.mark.parametrize("name", ["TELEGRAM_PROXY", "PROXY_ENCAR"])
def test_password_of_a_wrong_proxy_is_not_shown(env, name):
    with pytest.raises(ValueError) as caught:
        env(f"{name}=user:secret@h.test:1")
    assert "secret" not in str(caught.value) and "http://user:password@host:port" in str(caught.value)


def test_germany_appears_with_a_key(env):
    assert "mobilede" in env("BRIGHTDATA_API_KEY=k").sites
    assert env("SITES=dubizzle,mobilede\nBRIGHTDATA_API_KEY=k").sites == ["dubizzle", "mobilede"]


def test_no_window_on_a_machine_without_a_screen(env, monkeypatch):
    monkeypatch.setattr(main, "has_screen", lambda: False)
    assert env("").headless is True and env("HEADLESS=0").headless is False


# ---------- flags ----------

@pytest.fixture
def launch(env, monkeypatch):
    """Runs main() with flags and returns what the program was started with."""
    class Started(Exception):
        pass

    def fake(settings, dry, **kw):
        started.update(s=settings, dry=dry, **kw)
        return fake_runner

    async def run(*args):
        started["run"] = args

    fake_runner = type("Fake", (), {"run": staticmethod(run)})
    started = {}
    monkeypatch.setattr(main, "Runner", fake)

    def go(*flags):
        started.clear()
        monkeypatch.setattr(sys, "argv", ["carbot", *flags])
        main.main()
        return started

    env()
    return go


def test_flags(launch, monkeypatch):
    plain = launch()
    assert plain["run"] == (False, False, True) and plain["dry"] is False and plain["sources"] is None
    ui = launch("--ui", "--no-browser", "--port", "9100")
    assert ui["run"] == (False, True, False) and ui["s"].port == 9100 and ui["sources"] == ui["auctions"] == {}
    os.environ["BRIGHTDATA_API_KEY"] = "k"
    assert "mobilede" in launch()["s"].sites
    once = launch("--once", "--dry")
    assert once["run"] == (True, False, True) and once["dry"] is True and "mobilede" not in once["s"].sites


@pytest.mark.parametrize("flags", [["--once", "--ui"], ["--port", "0"], ["--port", "70000"], ["--port", "x"], ["--what"]])
def test_wrong_flags(launch, flags, capsys):
    with pytest.raises(SystemExit) as caught:
        launch(*flags)
    assert caught.value.code == 2 and "error" in capsys.readouterr().err


def test_mistake_in_env_stops_the_program_with_a_clear_message(launch):
    os.environ["SITES"] = "ebay"
    with pytest.raises(SystemExit, match="Error in .env: SITES"):
        launch()


# ---------- start and stop ----------

@pytest.fixture
def build(tmp_path, monkeypatch):
    """A program with an empty data folder, no network and no browser."""
    opened = []
    monkeypatch.setattr(main, "has_screen", lambda: True)
    monkeypatch.setattr(main.webbrowser, "open", opened.append)

    async def no_rates(self, force=False):
        return False

    monkeypatch.setattr("carbot.money.Rates.refresh", no_rates)

    def make(**kw):
        settings = kw.pop("settings", Settings(port=0, sites=["dubizzle", "encar"]))
        runner = Runner(settings, data=tmp_path / "data", **{"site": FakeSite(), "sources": {}, "auctions": {}, **kw})
        runner.opened = opened
        return runner

    return make


async def ask(port, target):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
    head, _, body = (await reader.read()).partition(b"\r\n\r\n")
    writer.close()
    return int(head.split()[1]), body


async def until(ready):
    for _ in range(1000):
        if ready():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("did not start")


@pytest.mark.asyncio
async def test_app_only_mode_with_an_empty_folder(build, tmp_path):
    runner, apis = build(site=None), []
    assert isinstance(runner.site, Dubizzle)
    open_app = runner.open_app

    async def remember(browser):
        apis.append(await open_app(browser))
        return apis[0]

    runner.open_app = remember
    job = asyncio.create_task(runner.run(ui=True, browser=True))
    await until(lambda: apis and runner.opened)
    assert runner.opened == [apis[0].url]
    status, body = await ask(apis[0].port, "/api/me")
    me = json.loads(body)
    assert status == 200 and me["telegram"] is False and me["prefs"]["sites"] == ["dubizzle"]
    status, body = await ask(apis[0].port, "/catalog.json")
    assert status == 200 and all(brand["models"] for brand in json.loads(body)["brands"])
    status, body = await ask(apis[0].port, "/")
    assert status == 200 and b"Car Parser" in body
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job
    assert not runner.site.running and {p.name for p in (tmp_path / "data").iterdir()} == {"cars.db", "catalog.json"}


@pytest.mark.asyncio
async def test_one_pass(build, tmp_path, monkeypatch):
    monkeypatch.setattr("carbot.main.SEND_GAP", 0)
    site = FakeSite()
    site.pages["ferrari"] = page([hit(1, created=1)])
    site.running = False
    settings = Settings(brands=["ferrari"], send_existing=True)
    await build(settings=settings, site=site).run(once=True)
    assert site.starts == site.closed == 1 and site.calls == ["ferrari"]
    assert [row["event"] for row in rows(tmp_path / "data" / "found.csv")] == ["new"]


@pytest.mark.asyncio
async def test_one_pass_sends_what_was_found_before_it_ends(build, monkeypatch):
    monkeypatch.setattr("carbot.main.SEND_GAP", 0)
    site, tg = FakeSite(), FakeTelegram()
    site.pages["ferrari"] = page([hit(1, created=1), hit(2, created=2)])
    await build(settings=Settings(brands=["ferrari"], chats=["42"], send_existing=True), site=site, tg=tg).run(once=True)
    assert tg.ids == [2, 1]


@pytest.mark.asyncio
async def test_closed_port_is_opened_again_and_dropped_connections_are_not_errors(build, caplog):
    runner = build()
    runner.api = await runner.open_app(browser=False)
    port, loop = runner.api.port, asyncio.get_running_loop()
    for _ in range(2):
        runner.api.server.close()  # that is how the socket looks after the error
        runner.loop_error(loop, {"message": "Accept failed on a socket", "exception": OSError(64, "gone")})
        await runner.api.reopening
        assert (await ask(port, "/api/me"))[0] == 200 and runner.api.port == port

    text = "Exception in callback _ProactorBasePipeTransport._call_connection_lost()"
    runner.loop_error(loop, {"message": text, "exception": ConnectionResetError(10054, "reset")})
    runner.loop_error(loop, {"message": "Task exception was never retrieved", "exception": OSError(22, "reset"),
                             "future": "<Task finished coro=<IocpProactor.accept.<locals>.accept_coro() done>"})
    assert "reset" not in caplog.text
    runner.loop_error(loop, {"message": "Something else", "exception": ValueError("strange")})
    assert "Something else" in caplog.text
    await runner.api.close()
    runner.store.close()


@pytest.mark.asyncio
async def test_busy_port_is_explained(build):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        runner = build(settings=Settings(port=other.getsockname()[1]))
        with pytest.raises(SystemExit, match="is busy.*--port"):
            await runner.run(browser=False)
    assert runner.opened == []


@pytest.mark.parametrize("code, kept", [(401, False), (404, False), (500, True), (None, True)])
@pytest.mark.asyncio
async def test_wrong_token_switches_only_telegram_off(runner, code, kept, caplog):
    async def me():
        raise TelegramError("getMe", code, "Unauthorized") if code else RuntimeError("no network")

    assert await runner.check_telegram()
    runner.tg.me = me
    assert not await runner.check_telegram()
    assert runner.user.telegram is kept
    assert ("TELEGRAM_BOT_TOKEN" in caplog.text) is not kept


@pytest.mark.asyncio
async def test_message_about_the_start(runner, choose, caplog):
    await runner.hello()
    choose(b={"ferrari": "*"}, sites=["encar"], lang="en")
    await runner.hello()
    assert runner.tg.notices == [
        "✅ Car Parser запущен\nМарки: Ferrari, Bugatti\nСайты: Dubizzle\nГде ищу на dubizzle: вся страна",
        "✅ Car Parser is running\nBrands: Ferrari\nSites: Encar"]
    choose(b={"ferrari": "*"}, city="abudhabi", lang="en")
    await runner.hello()
    runner.s.cities = ["sharjah"]
    await runner.hello()
    assert [text.splitlines()[-1] for text in runner.tg.notices[2:]] == [
        "Where on dubizzle: Abu Dhabi", "Where on dubizzle: Sharjah"]

    async def lost(text, chats):
        return 0

    runner.tg.notice = lost
    await runner.hello()
    assert "TELEGRAM_CHAT_ID" in caplog.text


def test_log_tells_what_is_watched(runner, choose, caplog):
    caplog.set_level("INFO", logger="carbot")
    runner.auctions = {"copart": SimpleNamespace(name="Copart"), "iaai": SimpleNamespace(name="")}
    choose(sites=["dubizzle"], auc={"src": ["copart"]})
    runner.log_watched()
    assert "watching: Dubizzle, Copart" in caplog.text and "switched off in the app: Encar, iaai" in caplog.text


@pytest.mark.asyncio
async def test_error_in_the_file_of_results_does_not_stop_the_program(runner, clock, monkeypatch, caplog):
    monkeypatch.setattr(runner.found, "flush", lambda: 1 / 0)
    clock.limit = 2
    with pytest.raises(asyncio.CancelledError):
        await runner.keep_found()
    assert "found.csv was not updated: division by zero" in caplog.text


@pytest.mark.asyncio
async def test_failed_rates_do_not_stop_the_program(runner, clock, monkeypatch, caplog):
    async def broken(force=False):
        raise OSError("disk full")

    monkeypatch.setattr(runner.rates, "refresh", broken)
    clock.limit = 2
    with pytest.raises(asyncio.CancelledError):
        await runner.keep_rates()
    assert caplog.text.count("disk full") == 2


def test_telegram_is_used_only_with_a_token_and_a_chat(build, tmp_path):
    for settings, dry, on in [(Settings(token="1:a", chats=["42"]), False, True), (Settings(token="1:a"), False, False),
                              (Settings(chats=["42"]), False, False), (Settings(token="1:a", chats=["42"]), True, False)]:
        runner = build(settings=settings, dry=dry)
        assert runner.user.telegram is on and bool(runner.tg) is on
        if runner.user.tg:
            asyncio.run(runner.user.tg.close())
        runner.store.close()
    assert not FakeTelegram().sent
