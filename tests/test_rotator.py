"""Proxies for dubizzle and the page with a check."""
import httpx
import pytest

from carbot.browser import looks_like_captcha
from carbot.rotator import LinkRefused, Rotator, _open_link, parse_proxies

A, B = "http://u:p@a.test:8000", "socks5://b.test:1080"
LINK = "https://changeip.test/?proxy_key=secret123"


async def nap(seconds):
    return None


def test_proxy_list_is_parsed_with_direct_and_duplicates():
    assert parse_proxies("") == [None] and parse_proxies(None) == [None]
    assert parse_proxies(A) == [A]
    assert parse_proxies(f"direct, {A} ,{A}, {B}") == [None, A, B]
    sessions = [f"http://login__cr.ae;sessid.{n}:pass@gw.test:823" for n in (1, 2)]
    assert parse_proxies(",".join(sessions)) == sessions


@pytest.mark.parametrize("raw", [
    "socks5://user:hunter2@b.test:1080", "a.test:8000", "http://user:hunter2@a.test",
    "ftp://user:hunter2@a.test:21", "http://user:hunter2@a.test:port"])
def test_bad_proxy_is_rejected_without_leaking_the_password(raw):
    with pytest.raises(ValueError) as e:
        parse_proxies("direct," + raw)
    assert "address 2" in str(e.value) and "hunter2" not in str(e.value)


@pytest.mark.asyncio
async def test_rotator_goes_round_the_list_and_keeps_a_gap():
    t = [0.0]
    r = Rotator([None, A, B], gap=120, clock=lambda: t[0])
    assert r.enabled and r.current is None and r.wait_left() == 0
    assert await r.change() == "proxy a.test:8000" and r.current == A
    assert r.wait_left() == 120
    t[0] = 100
    assert r.wait_left() == 20
    await r.change()
    assert await r.change() == "directly" and r.changes == 3
    assert not Rotator([None]).enabled and not Rotator([A]).enabled


@pytest.mark.asyncio
async def test_change_link_is_opened_and_its_key_never_shows_in_errors(monkeypatch):
    monkeypatch.setattr("carbot.rotator.asyncio.sleep", nap)
    calls = []

    async def ok(url):
        calls.append(url)
        return 200

    r = Rotator([A], link=LINK, open_link=ok)
    assert r.enabled and await r.change() == "proxy a.test:8000, new IP by the link"
    assert calls == [LINK] and r.current == A

    async def refused(url):
        return 503

    async def down(url):
        raise httpx.ConnectError(f"{url} unreachable")

    for open_link, text in ((refused, "503"), (down, "ConnectError")):
        r = Rotator([A], link=LINK, open_link=open_link)
        with pytest.raises(RuntimeError) as e:
            await r.change()
        assert text in str(e.value) and "secret123" not in str(e.value)
        assert r.wait_left() > 0 and r.changes == 0


def test_imperva_page_is_recognised_as_captcha():
    assert looks_like_captcha('<iframe id="main-iframe" src="/_Incapsula_Resource?SWUDNSAI=31"></iframe>'
                              "Request unsuccessful. Incapsula incident ID: 1-2")
    assert looks_like_captcha("<html></html>", ["https://dubai.dubizzle.com/_Incapsula_Resource?x=1"])
    assert not looks_like_captcha('<script id="__NEXT_DATA__">{}</script><script src="/_Incapsula_Resource">')
    assert not looks_like_captcha("")
    assert not looks_like_captcha("<html>502 Bad Gateway</html>", ["about:blank"])


@pytest.mark.asyncio
async def test_change_link_is_called_like_a_browser_and_json_refusal_counts_as_failure():
    seen = []

    def answer(body):
        def handler(request):
            seen.append(request.headers["user-agent"])
            return httpx.Response(200, json=body)
        return httpx.MockTransport(handler)

    assert await _open_link(LINK, transport=answer({"status": "ok", "new_ip": "1.2.3.4"})) == 200
    assert seen[0].startswith("Mozilla/5.0") and "Chrome/" in seen[0]
    with pytest.raises(LinkRefused) as e:
        await _open_link(LINK, transport=answer({"status": "err", "code": 7, "message": "limit"}))
    assert "status=err" in str(e.value) and "code=7" in str(e.value) and "secret123" not in str(e.value)

    async def refused(url):
        return await _open_link(url, transport=answer({"status": "err", "code": 7}))

    r = Rotator([A], link=LINK, open_link=refused)
    with pytest.raises(RuntimeError) as e:
        await r.change()
    assert "status=err" in str(e.value) and "secret123" not in str(e.value)


@pytest.mark.asyncio
async def test_direct_first_then_a_proxy_whose_ip_is_renewed_by_the_link(monkeypatch):
    monkeypatch.setattr("carbot.rotator.asyncio.sleep", nap)
    calls, answer = [], [200]

    async def link(url):
        calls.append(url)
        return answer[0]

    r = Rotator([None, A], link=LINK, open_link=link)
    assert r.enabled and r.current is None
    assert await r.change() == "proxy a.test:8000" and calls == []
    assert await r.change() == "proxy a.test:8000, new IP by the link" and calls == [LINK] and r.current == A
    answer[0] = 500
    assert await r.change() == "directly" and calls == [LINK, LINK] and r.changes == 3
    assert not Rotator([None], link=LINK).enabled
