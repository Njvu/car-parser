"""Exchange rates and how prices are written."""
import json

import httpx
import pytest

from carbot.money import FALLBACK, META_KEY, REFRESH_SEC, Rates, amount, from_aed, parse_ecb, step
from carbot.store import Store

ECB_XML = """<Envelope><Cube>
    <Cube currency='USD' rate='1.10'/>
    <Cube currency='JPY' rate='160'/>
    <Cube currency='KRW' rate='1450'/>
    <Cube currency='CAD' rate='1.50'/>
</Cube></Envelope>"""


def test_parse_ecb_converts_per_euro_to_aed_per_unit():
    rates = parse_ecb(ECB_XML)
    euro = 1.10 * 3.6725
    assert rates == pytest.approx({"AED": 1, "USD": 3.6725, "EUR": euro,
                                   "JPY": euro / 160, "KRW": euro / 1450, "CAD": euro / 1.50})


def test_parse_ecb_requires_usd():
    with pytest.raises(ValueError):
        parse_ecb("<Cube currency='JPY' rate='160'/>")


@pytest.mark.asyncio
async def test_rates_refresh_persists_throttles_and_keeps_old_rates_on_failure(tmp_path, caplog):
    store = Store(tmp_path / "cars.db")
    now = [1_800_000_000.0]
    calls = []

    async def fetch():
        calls.append(now[0])
        if len(calls) > 1:
            raise httpx.ConnectTimeout("")
        return ECB_XML

    try:
        rates = Rates(store, fetch=fetch, clock=lambda: now[0])
        assert await rates.refresh() is True
        saved = json.loads(store.get_meta(META_KEY))
        assert saved["at"] == now[0]
        assert saved["aed"] == pytest.approx(parse_ecb(ECB_XML))
        reloaded = Rates(store, clock=lambda: now[0])
        assert reloaded.updated == now[0]
        assert reloaded.aed == pytest.approx(rates.aed)

        now[0] += REFRESH_SEC - 1
        assert await rates.refresh() is False
        assert len(calls) == 1
        before = dict(rates.aed)
        now[0] += 1
        assert await rates.refresh() is False
        assert len(calls) == 2
        assert rates.aed == before and "not updated (ConnectTimeout)" in caplog.text
        assert json.loads(store.get_meta(META_KEY)) == saved
    finally:
        store.close()


def test_to_aed_handles_missing_amount_and_unknown_currency():
    rates = Rates()
    assert rates.to_aed(None, "KRW") is None
    assert rates.to_aed(1000, "UNKNOWN") is None
    rates.aed["KRW"] = 0.0026
    assert rates.to_aed(50_000_000, "KRW") == 130_000


@pytest.mark.parametrize(("currency", "expected"), [
    ("AED", "1 000 AED"), ("USD", "$1 000"), ("CAD", "C$1 000"),
    ("EUR", "1 000 €"), ("JPY", "1 000 ¥"), ("KRW", "1 000 ₩"),
])
def test_amount_formats_currencies(currency, expected):
    assert amount(1000, currency) == expected


def test_converted_price_is_rounded_for_cheap_currencies():
    assert [step(rate) for rate in (FALLBACK["KRW"], FALLBACK["JPY"], FALLBACK["USD"], 1.0, 0)] == [1000, 100, 1, 1, 1]
    rates = {"KRW": 0.002534567}
    assert from_aed(253_457, "KRW", rates) == 100_000_118
    assert from_aed(253_457, "KRW", rates, nice=True) == 100_000_000


@pytest.mark.parametrize("saved", ["{broken", "[]", '{"aed": {"USD": "x", "JPY": -1}, "at": null}'])
def test_broken_saved_rates_are_ignored(store, saved):
    store.set_meta(META_KEY, saved)
    assert Rates(store).aed == FALLBACK
