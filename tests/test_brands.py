"""Table of brands: codes for every site and what the parsers ask for."""
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from carbot.brands import DEFAULT_BRANDS, MAKES, MOBILEDE
from carbot.sources import SourceError, autotrader, carsensor, encar

FIXTURES = Path(__file__).parent / 'fixtures'
STARTERS = ['ferrari', 'rolls-royce', 'bugatti', 'koenigsegg', 'porsche', 'mercedes-benz']


def dupes(values):
    return [v for v, n in Counter(values).items() if n > 1]


def test_table_sanity():
    assert len(MAKES) >= 25
    assert list(MAKES)[:6] == STARTERS and DEFAULT_BRANDS == STARTERS
    for slug, make in MAKES.items():
        assert make.slug == slug and re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', slug)
        assert make.name and make.default == (slug in STARTERS)
        assert make.autotrader or make.encar or make.carsensor or make.names, slug
    assert set(MOBILEDE) == set(MAKES)
    makes = MAKES.values()
    assert not dupes(m.autotrader for m in makes if m.autotrader)
    assert not dupes(m.encar for m in makes if m.encar)
    assert not dupes(code for m in makes for code in m.carsensor)
    assert not dupes(n.lower() for m in makes for n in {*m.names, m.name})


def test_parsers_take_codes_from_the_table():
    assert autotrader.IDS == {m.slug: m.autotrader for m in MAKES.values() if m.autotrader}
    assert encar.NAMES == {m.slug: m.encar for m in MAKES.values() if m.encar}
    assert carsensor.CODES == {m.slug: m.carsensor for m in MAKES.values() if m.carsensor}
    for module in (autotrader, encar, carsensor):
        assert not isinstance(getattr(module, 'MAKES'), dict) or module.MAKES is MAKES


def jst_day(days_back=0):
    """Day as Carsensor writes it (M/D), Japanese time."""
    now = datetime.now(timezone(timedelta(hours=9))) - timedelta(days=days_back)
    return f"{now.month}/{now.day}"


TODAY, YESTERDAY = jst_day(), jst_day(1)


def page(make='メルセデス・ベンツ', day=None):
    day = day or TODAY
    html = (FIXTURES / 'carsensor' / 'list.html').read_text(encoding='utf-8')
    html = re.sub(r'(<span class="labelIcon--data">).*?(</span>)', rf'\g<1>{day}\2', html)
    return html.replace('<p>メルセデス・ベンツ</p>', f'<p>{make}</p>')


def test_carsensor_parse_list_with_requested_brand():
    porsche = page('ポルシェ')
    assert {c.brand_slug for c in carsensor.parse_list(porsche)} == {'porsche'}
    assert carsensor.parse_list(page(), 'porsche') == []  # another known brand is skipped
    odd = page('なぞのメーカー')
    assert carsensor.parse_list(odd) == []
    cars = carsensor.parse_list(odd, 'porsche')  # an unknown spelling goes to the brand we asked for
    assert len(cars) == 3 and {(c.brand_slug, c.make) for c in cars} == {('porsche', 'Porsche')}


@pytest.fixture
def sleeps(monkeypatch):
    calls = []

    async def fake_sleep(seconds):
        calls.append(seconds)
    monkeypatch.setattr(carsensor.asyncio, 'sleep', fake_sleep)
    return calls


async def run(handler, brands):
    s = carsensor.Carsensor()
    s.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        return await s.poll(brands)
    finally:
        await s.close()


@pytest.mark.asyncio
async def test_carsensor_asks_each_make_separately(monkeypatch, sleeps):
    monkeypatch.setattr(carsensor, 'has_today', lambda html: False)
    pages = {'*'.join(MAKES['mercedes-benz'].carsensor): page(), 'PO': page('ポルシェ'), 'LG': page('ランボルギーニ')}
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, text=pages[request.url.params['BRDC']])
    result = await run(handler, ['mercedes-benz', 'porsche', 'koenigsegg', 'lamborghini', 'unknown', 'porsche'])
    assert list(result) == ['mercedes-benz', 'porsche', 'lamborghini']  # the site does not have koenigsegg
    assert [r.url.params['BRDC'] for r in requests] == list(pages) == ['ME*AM*MM*AG', 'PO', 'LG']
    assert all(r.url.path == '/usedcar/search.php' and r.url.params['SORT'] == '19' for r in requests)
    for slug, cars in result.items():
        assert len(cars) == 3 and {c.brand_slug for c in cars} == {slug}
    assert sleeps == [carsensor.PAUSE] * (len(requests) - 1)


@pytest.mark.asyncio
async def test_carsensor_failure_of_one_make_stays_with_it(monkeypatch, sleeps):
    monkeypatch.setattr(carsensor, 'has_today', lambda html: False)

    def handler(request):
        if request.url.params['BRDC'] == 'PO':
            return httpx.Response(503)
        return httpx.Response(200, text=page())
    result = await run(handler, ['porsche', 'mercedes-benz'])
    assert isinstance(result['porsche'], SourceError)
    assert len(result['mercedes-benz']) == 3


@pytest.mark.asyncio
async def test_carsensor_pages_capped_per_make(monkeypatch, sleeps):
    monkeypatch.setattr(carsensor, 'has_today', lambda html: True)  # every page has listings of today
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, text=page('ポルシェ' if request.url.params['BRDC'] == 'PO' else 'フェラーリ'))
    result = await run(handler, ['porsche', 'ferrari'])
    assert len(requests) == 2 * carsensor.MAX_PAGES == 20
    paths = [r.url.path for r in requests[:carsensor.MAX_PAGES]]
    assert paths == ['/usedcar/search.php'] + [f'/usedcar/index{n}.html' for n in range(2, 11)]
    assert 'STID' in requests[0].url.params and 'STID' not in requests[1].url.params
    assert len(result['porsche']) == 3 and len(result['ferrari']) == 3  # the same listing on several pages


@pytest.mark.asyncio
async def test_carsensor_reads_pages_while_today(monkeypatch, sleeps):
    monkeypatch.setattr(carsensor, 'has_today', lambda html: TODAY in html)
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, text=page(day=TODAY if len(requests) < 3 else YESTERDAY))
    result = await run(handler, ['mercedes-benz'])
    assert len(requests) == 3 and requests[-1].url.path == '/usedcar/index3.html'
    assert len(result['mercedes-benz']) == 3


@pytest.mark.asyncio
async def test_autotrader_one_request_for_all_makes_of_size_50():
    requests = []
    payload = (FIXTURES / 'autotrader' / 'list.json').read_text(encoding='utf-8')

    def handler(request):
        requests.append(request)
        return httpx.Response(200, text=payload)
    s = autotrader.AutoTrader()
    s.build = 'b'
    s.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        result = await s.poll(['mercedes-benz', 'lamborghini', 'pagani'])
    finally:
        await s.close()
    assert len(requests) == 1 and requests[0].url.params['size'] == '50'
    assert requests[0].url.params['mmmv'] == '47|||,41|||'
    assert set(result) == {'mercedes-benz', 'lamborghini'} and len(result['mercedes-benz']) == 2


@pytest.mark.asyncio
async def test_encar_one_request_for_all_makes_with_a_name():
    requests = []
    payload = (FIXTURES / 'encar' / 'list.json').read_text(encoding='utf-8')

    def handler(request):
        requests.append(request)
        return httpx.Response(200, text=payload)
    s = encar.Encar()
    s.build = 'b'
    s.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        result = await s.poll(['porsche', 'bentley', 'pagani'])
    finally:
        await s.close()
    action = json.loads(requests[0].url.params['search'])['action']
    assert len(requests) == 1 and action == '(And.Hidden.N._.(C.CarType.A._.(Or.Manufacturer.포르쉐._.Manufacturer.벤틀리.)))'
    assert set(result) == {'porsche', 'bentley'} and len(result['porsche']) == 2 and result['bentley'] == []
