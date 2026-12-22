"""AutoTrader, Encar and Carsensor: reading their answers.

The samples in tests/fixtures are shortened, the ids, seller names, addresses and links in them are invented."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from carbot.sources import SourceError, autotrader, carsensor, encar

FIXTURES = Path(__file__).parent / 'fixtures'


def fixture(site, name):
    return (FIXTURES / site / name).read_text(encoding='utf-8')


def test_autotrader_list_and_detail():
    data = json.loads(fixture('autotrader', 'list.json'))
    cars = autotrader.parse_list(data)
    assert len(cars) == 2  # the first two are ads, Jeep is not in our list
    car = cars[0]
    assert (car.id, car.brand_slug, car.model) == ('00000000-0000-4000-8000-000000000003', 'mercedes-benz', 'AMG GT')
    assert (car.price, car.year, car.km, car.seller, car.seller_type) == (150000, 2019, 20000, 'private', 'OW')
    assert car.location == 'Hamilton, ON' and car.currency == 'CAD'
    assert car.photos[0].startswith('https://') and car.photos[0].endswith('/1280x960.webp')
    data['pageProps']['listings'][2]['price']['priceRaw'] = 1  # that is how "call for price" looks
    assert autotrader.parse_list(data)[0].price is None
    posted = datetime(2026, 12, 6, 10, tzinfo=timezone.utc)
    assert autotrader.parse_detail(json.loads(fixture('autotrader', 'detail.json'))) == int(posted.timestamp())


def test_encar_list():
    cars = encar.parse_list(json.loads(fixture('encar', 'list.json')))
    assert len(cars) == 4  # leasing is skipped
    car = cars[0]
    assert (car.id, car.brand_slug, car.model) == ('10000001', 'mercedes-benz', 'E-Class')
    assert (car.price, car.year, car.km, car.location, car.seller_type) == (48900000, 2018, 95000, 'Gyeonggi', 'DL')
    assert car.photos[0].startswith('https://ci.encar.com/') and '_001' in car.photos[0]
    assert (cars[2].brand_slug, cars[2].model) == ('porsche', '911') and cars[3].model == 'Panamera'


def test_encar_time_of_posting():
    """The time of the first advertisement is used for listings of the last three days that were not posted again."""
    now = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)
    first_added = datetime(2026, 12, 6, 10, 40, tzinfo=timezone.utc)
    page = fixture('encar', 'detail.html')
    assert encar.parse_detail(page, now) == int(first_added.timestamp())
    page = page.replace('"firstAdvertisedDateTime": "2026-12-06T19:40:00"', '"firstAdvertisedDateTime": "2026-12-06T20:00:00"')
    advertised = datetime(2026, 12, 6, 11, tzinfo=timezone.utc)
    assert encar.parse_detail(page, now) == int(advertised.timestamp())
    assert encar.parse_detail(page, now + timedelta(hours=73)) == int(first_added.timestamp())
    again = page.replace('"reRegistered": false', '"reRegistered": true')
    assert encar.parse_detail(again, now) == int(first_added.timestamp())


def test_carsensor_list():
    cars = carsensor.parse_list(fixture('carsensor', 'list.html'))
    assert len(cars) == 3
    car = cars[0]
    assert (car.id, car.brand_slug, car.model) == ('AU0000000001', 'mercedes-benz', 'C-Class')
    assert (car.price, car.year, car.km, car.seller_type) == (6056000, 2026, 6000, 'DL')
    assert car.location.startswith('Tokyo') and car.photos[0].startswith('https://')
    assert car.url.startswith('https://www.carsensor.net/')


def test_bad_shapes_raise_source_error():
    with pytest.raises(SourceError):
        autotrader.parse_list({})
    with pytest.raises(SourceError):
        encar.parse_list({})


@pytest.mark.asyncio
@pytest.mark.parametrize('module,source', [(autotrader, autotrader.AutoTrader), (encar, encar.Encar)])
async def test_poll_refreshes_build_and_splits(module, source):
    requests = []
    payload = fixture(source.key, 'list.json')

    def handler(request):
        requests.append(request)
        if '/_next/data/' not in request.url.path:
            return httpx.Response(200, text='<script id="__NEXT_DATA__">{"buildId":"new"}</script>')
        if '/old/' in request.url.path:
            return httpx.Response(404)
        return httpx.Response(200, text=payload)
    s = source()
    s.build = 'old'
    s.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        result = await s.poll(['mercedes-benz', 'porsche', 'ferrari', 'unknown'])
        assert set(result) == {'mercedes-benz', 'porsche', 'ferrari'}
        assert result['mercedes-benz'] and result['ferrari'] == []
        assert len(requests) == 3 and '/new/' in requests[-1].url.path
        if source is encar.Encar:
            assert json.loads(requests[-1].url.params['search'])['sort'] == 'CreatedDate'
        else:
            assert '47|||' in requests[-1].url.params['mmmv']
    finally:
        await s.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('source', [autotrader.AutoTrader, encar.Encar, carsensor.Carsensor])
async def test_poll_failure_per_brand(source):
    s = source()
    s.http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    try:
        result = await s.poll(['porsche', 'ferrari', 'unknown'])
        assert set(result) == {'porsche', 'ferrari'}
        assert all(isinstance(v, SourceError) for v in result.values())
    finally:
        await s.close()


@pytest.mark.asyncio
async def test_carsensor_pages_stop_after_last_today(monkeypatch):
    page = fixture('carsensor', 'list.html')
    page = re.sub(r'(<span class="labelIcon--data">).*?(</span>)', r'\g<1>1/2\2', page)
    today = datetime(2026, 1, 2, 12, tzinfo=timezone(timedelta(hours=9)))
    assert carsensor.has_today(page, today)
    yesterday = page.replace('1/2</span>', '1/1</span>')
    assert not carsensor.has_today(yesterday, today)
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, text=page if len(requests) == 1 else yesterday)

    async def no_sleep(_):
        pass

    has_today, fresh_days = carsensor.has_today, carsensor.fresh_days
    monkeypatch.setattr(carsensor.asyncio, 'sleep', no_sleep)
    monkeypatch.setattr(carsensor, 'has_today', lambda html: has_today(html, today))
    monkeypatch.setattr(carsensor, 'fresh_days', lambda: fresh_days(today))
    s = carsensor.Carsensor()
    s.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        result = await s.poll(['mercedes-benz', 'koenigsegg'])
        assert len(requests) == 2 and requests[1].url.path == '/usedcar/index2.html'
        assert len(result['mercedes-benz']) == 3
        assert 'koenigsegg' not in result
    finally:
        await s.close()


def test_carsensor_fresh_days():
    jst = timezone(timedelta(hours=9))
    assert carsensor.fresh_days(datetime(2026, 12, 6, 15, tzinfo=jst)) == {'12/6'}
    assert carsensor.fresh_days(datetime(2026, 12, 7, 1, tzinfo=jst)) == {'12/7', '12/6'}  # soon after midnight
    assert carsensor.fresh_days(datetime(2027, 1, 1, 0, 30, tzinfo=jst)) == {'1/1', '12/31'}
    assert carsensor.labels(fixture('carsensor', 'list.html'))['AU0000000001'] == '12/6'
