"""Copart and IAAI: reading their answers and one pass over the brands.

The samples in tests/fixtures/auctions are shortened, the lot numbers, VINs and photo links in them are invented."""
import json
from datetime import datetime, timedelta, timezone
from importlib import import_module
from pathlib import Path

import httpx
import pytest

from carbot.auction_sources import WallError, copart, iaai, miles_to_km, nice, place, whole
from carbot.auctions import AUCTION_SOURCES, GONE_AFTER, AuctionSource, Lot
from carbot.brands import MAKES
from carbot.sources import SourceError

FIXTURES = Path(__file__).parent / "fixtures" / "auctions"
NOW = 1797682300  # a little before the sales in the samples
CST = timezone(timedelta(hours=-6))
WALL = '<html><head><script src="/_Incapsula_Resource?SWJIYLWA=0"></script></head><body></body></html>'


def fixture(site: str, name: str) -> str:
    return (FIXTURES / site / name).read_text(encoding="utf-8")


def by_id(lots: list[Lot]) -> dict[str, Lot]:
    return {lot.lot_id: lot for lot in lots}


def source(cls, handler):
    src = cls()
    src.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    src.pause, src.clock = 0, lambda: NOW
    return src


# ---------- common ----------

def test_helpers():
    assert nice("CARRERA 4S/CARRERA S") == "Carrera 4S/Carrera S"
    assert nice("  PANAMERA E-HYBRID   S ") == "Panamera E-Hybrid S"
    assert nice("RANGE ROVER SPORT 3.0L V6 HSE") == "Range Rover Sport 3.0L V6 HSE" and nice("") == ""
    assert place("FT. PIERCE") == "Ft. Pierce" and place("WATER/FLOOD") == "Water/Flood"
    assert miles_to_km(100) == 161 and miles_to_km("38556.0") == 62050
    assert miles_to_km(0) is miles_to_km(None) is miles_to_km("n/a") is None
    assert whole("$19,000") == 19000 and whole(54000.0) == 54000
    assert whole(0) is whole("") is whole(None) is None


def test_registry():
    assert set(AUCTION_SOURCES) == {"copart", "iaai"}  # the list of auctions, add a new one here
    for key, (module, name) in AUCTION_SOURCES.items():
        src = getattr(import_module(module), name)("http://proxy.test:1")
        assert isinstance(src, AuctionSource) and src.key == key and src.name and src.proxy
        # a lot without a sale date lives GONE_AFTER, so there must be another pass before that
        assert 0 < src.interval * 2 <= GONE_AFTER
    assert set(copart.MAKE_NAMES) == set(iaai.MAKE_PATHS) == set(MAKES)


@pytest.mark.parametrize("cls", [copart.Copart, iaai.IAAI])
@pytest.mark.asyncio
async def test_check_for_robots_stops_the_pass(cls):
    asked = []

    def handler(request):
        asked.append(request)
        return httpx.Response(200, text=WALL)

    src = source(cls, handler)
    with pytest.raises(WallError):
        await src.poll(["ferrari", "porsche", "bmw"])
    await src.close()
    assert len(asked) == 1  # no more requests after that


@pytest.mark.parametrize("cls", [copart.Copart, iaai.IAAI])
@pytest.mark.asyncio
async def test_pass_fails_only_if_every_brand_failed(cls):
    src = source(cls, lambda request: httpx.Response(503, text="busy"))
    with pytest.raises(SourceError, match="HTTP 503"):
        await src.poll(["ferrari", "porsche"])
    assert await src.poll([]) == [] and await src.poll(["no-such-brand"]) == []
    await src.close()


# ---------- Copart ----------

def test_copart_lots():
    lots = copart.parse(json.loads(fixture("copart", "search.json")), "ferrari", NOW)
    assert [lot.lot_id for lot in lots] == ["70000001", "70000002", "70000004", "70000005"]  # Canada is skipped
    assert lots[0] == Lot(
        source="copart", lot_id="70000001", brand_slug="ferrari", title="2019 Ferrari 488 GTB", make="Ferrari",
        model="488 GTB", year=2019, km=None, bid=54000, buy_now=122000, currency="USD", sale_at=1797879600,
        location="Denver South, CO", damage="Side", photo="https://images.example.test/lots/70000001_thb.jpg",
        url="https://www.copart.com/lot/70000001/salvage-2019-ferrari-488-gtb-co-denver-south")
    assert (lots[1].title, lots[1].km, lots[1].damage) == ("2012 Ferrari California", 62050, "Minor Dent/Scratches")
    undated = lots[2]  # the date of the sale is not set yet, but the lot is listed
    assert (undated.sale_at, undated.bid, undated.buy_now, undated.km) == (0, None, None, None)


def test_copart_skips_finished_sales():
    data = json.loads(fixture("copart", "search.json"))
    later = 1797879600 + 1
    left = by_id(copart.parse(data, "ferrari", later))
    assert "70000001" not in left and "70000004" in left
    data["data"]["results"]["content"][1]["dynamicLotDetails"]["lotSold"] = True
    assert "70000002" not in by_id(copart.parse(data, "ferrari", NOW))


def test_copart_strange_answers():
    for data in ({"returnCode": 1, "data": {}}, {"returnCode": 0, "returnCodeDesc": "Failure"}, [], {}):
        with pytest.raises(SourceError):
            copart.parse(data, "ferrari", NOW)
    assert copart.parse({"data": {"results": {"content": [1, {}, {"ln": 5}]}}}, "ferrari", NOW)[0].title == "Ferrari"


@pytest.mark.asyncio
async def test_copart_pass():
    asked = []

    def handler(request):
        assert request.method == "POST" and str(request.url) == copart.SEARCH
        body = json.loads(request.content)
        asked.append(body["filter"]["MAKE"])
        assert body["filter"]["VEHT"] == ["vehicle_type_code:VEHTYPE_V"] and body["size"] == 100
        return httpx.Response(200, text=fixture("copart", "search.json")) if len(asked) == 1 else httpx.Response(503)

    src = source(copart.Copart, handler)
    lots = await src.poll(["ferrari", "no-such-brand", "mclaren", "ferrari"])
    await src.close()
    assert asked == [['lot_make_desc:"FERRARI"'],
                     ['lot_make_desc:"MCLAREN AUTOMOTIVE"', 'lot_make_desc:"MCLAREN"']]
    assert len(lots) == 4  # the brand that failed does not spoil the rest


# ---------- IAAI ----------

def test_iaai_lots():
    lots = iaai.parse(fixture("iaai", "porsche.html"), "porsche", NOW)
    assert [lot.lot_id for lot in lots] == ["40000001", "40000002", "40000003", "40000004"]
    assert lots[0] == Lot(
        source="iaai", lot_id="40000001", brand_slug="porsche", title="2018 Porsche Panamera 4", make="Porsche",
        model="Panamera", year=2018, km=62700, bid=None, buy_now=19000, currency="USD",
        sale_at=int(datetime(2026, 12, 21, 8, 30, tzinfo=CST).timestamp()), location="Englishtown, New Jersey",
        damage="Left & Right Side", photo="https://vis.iaai.com/resizer?imageKeys=40000001~SID~I1&width=400&height=300",
        url="https://www.iaai.com/VehicleDetail/40000001~US")
    _, second, undated, burnt = lots
    assert (second.title, second.model, second.km) == ("2007 Porsche 911 Carrera 4S/Carrera S", "911", 69174)
    assert second.location == "Santa Clarita, CA"  # the car is not in the yard of the branch
    assert (undated.title, undated.sale_at, undated.km) == ("2010 Porsche Boxster S", 0, None)
    assert (burnt.km, burnt.location, burnt.damage) == (None, "Fairbanks, AK", "Total Burn")  # broken dashboard


def test_iaai_skips_finished_sales_and_motorcycles():
    page = fixture("iaai", "porsche.html")
    later = int(datetime(2026, 12, 21, 12, tzinfo=CST).timestamp())
    assert list(by_id(iaai.parse(page, "porsche", later))) == ["40000003", "40000004"]
    bike = page.replace("Vehicle Type: Automobiles", "Vehicle Type: Motorcycles", 1)
    assert "40000001" not in by_id(iaai.parse(bike, "porsche", NOW))


def test_iaai_takes_only_lots_in_the_usa():
    page = fixture("iaai", "porsche.html").replace("40000002~US", "40000002~CA")
    assert list(by_id(iaai.parse(page, "porsche", NOW))) == ["40000001", "40000003", "40000004"]


def test_iaai_time_of_the_sale():
    def shown(text):
        return f'<span class="data-list__value data-list__value--action">{text}</span>'

    button = ("<a onclick=\"AddDelWatch(this, '1~US', '611','6/15/2027 10:00:00&#x202F;AM &#x2B;00:00','1_1','Prebid')"
              "; return true;\"></a>")
    summer = int(datetime(2027, 6, 15, 15, tzinfo=timezone.utc).timestamp())
    assert iaai.sale_time(button + shown("Tue Jun 15, 10am CDT"), NOW) == summer
    assert iaai.sale_time(shown("Tue Jun 15, 10am CDT"), NOW) == summer  # no year: the nearest one
    assert iaai.sale_time(shown("Mon Jan 4, 12pm CST"), NOW) == int(datetime(2027, 1, 4, 12, tzinfo=CST).timestamp())
    assert iaai.sale_time(shown("Auction Not Assigned"), NOW) == 0


def test_iaai_strange_pages():
    assert iaai.parse('<div data-currentpage="1" data-resultcount="0"></div>', "koenigsegg", NOW) == []
    with pytest.raises(WallError):
        iaai.parse(WALL, "porsche", NOW)
    with pytest.raises(SourceError):
        iaai.parse("<html><body>Something else</body></html>", "porsche", NOW)


@pytest.mark.asyncio
async def test_iaai_pass():
    asked = []

    def handler(request):
        asked.append(request.url.raw_path.decode())
        assert request.method == "GET" and request.url.host == "www.iaai.com"
        return httpx.Response(200, text=fixture("iaai", "porsche.html") if len(asked) == 1
                              else '<div data-resultcount="0"></div>') if len(asked) < 3 else httpx.Response(500)

    src = source(iaai.IAAI, handler)
    lots = await src.poll(["porsche", "land-rover", "ferrari", "no-such-brand"])
    await src.close()
    assert asked == ["/Vehiclelisting/Porsche", "/Vehiclelisting/Land%20Rover", "/Vehiclelisting/Ferrari"]
    assert len(lots) == 4 and {lot.brand_slug for lot in lots} == {"porsche"}
