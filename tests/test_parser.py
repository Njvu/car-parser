"""Data of a dubizzle page: listings and models."""
import json

import pytest

from carbot.parser import NoData, car_from_hit, models_from, page_data, parse_listing_page


def page(data):
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'


def detail(label, slug, value):
    return {"en": {"label": label, "value": value}, "slug": slug}


def hit(id, seller_type):
    return {
        "id": id, "name": {"en": "Ferrari SF90", "ar": "سيارة"},
        "price": 1000000, "seller_type": seller_type,
        "created_at": 1700000000, "added": 1700000100,
        "absolute_url": {"en": "https://example.test/car"},
        "photo_thumbnails": ["https://example.test/1.png?impolicy=lpv&x=1"],
        "location_list": {"en": ["UAE", "Dubai", "Al Quoz", "Area"]},
        "category": {"en": ["Used Cars", "Ferrari", "SF90 Stradale"],
                     "slug": ["used-cars", "ferrari", "sf90-stradale"]},
        "details": {
            "Year": detail("Year", "year", 2023),
            "Kilometers": detail("Kilometers", "kilometers", 10200),
            "Make": detail("Make", "make", "Ferrari"),
            "Model": detail("Model", "model", "SF90 Stradale"),
            "Regional Specs": detail("Regional Specs", "regional_specs", "GCC Specs"),
        },
    }


def test_parse_nested_listing_action_and_skip_bad_hit():
    broken = hit(3, "OW")
    del broken["id"]
    action = {"type": "listings/fetchListingDataForQuery/fulfilled", "payload": {
        "hits": [hit(1, "OW"), broken, hit(2, "DL")], "pagination": {"totalHits": 2},
    }}
    html = page({"props": {"pageProps": {"reduxWrapperActionsGIPP": [
        {"type": "other", "payload": {}}, action,
    ]}}})
    cars, total = parse_listing_page(html)
    assert total == 2
    assert [c.id for c in cars] == [1, 2]
    assert [c.seller for c in cars] == ["owner", "dealer"]
    for car in cars:
        assert (car.title, car.make, car.model) == ("Ferrari SF90", "Ferrari", "SF90 Stradale")
        assert (car.price, car.year, car.km, car.specs) == (1000000, 2023, 10200, "GCC Specs")
        assert car.location == "Dubai, Al Quoz, Area"
        assert car.url == "https://example.test/car"
        assert car.photos == ["https://example.test/1.png?impolicy=dpc&x=1"]
        assert (car.created_at, car.added) == (1700000000, 1700000100)
        assert (car.brand_slug, car.model_slug) == ("ferrari", "sf90-stradale")
    assert [c.seller_type for c in cars] == ["OW", "DL"]


@pytest.mark.parametrize("html", ["<html></html>", page({"props": {"pageProps": {"reduxWrapperActionsGIPP": [{"type": "other"}]}}})])
def test_missing_data_raises(html):
    with pytest.raises(NoData):
        parse_listing_page(html)


def test_odd_category_and_huge_numbers_do_not_break_a_listing():
    odd = hit(7, "OW")
    odd["category"] = {"en": "Used Cars", "slug": "used-cars"}
    odd["price"] = 10 ** 30
    odd["details"]["Kilometers"] = detail("Kilometers", "kilometers", float("inf"))
    plain = hit(8, "DL")
    plain["category"] = None
    action = {"type": "listings/fetchListingDataForQuery/fulfilled", "payload": {"hits": [odd, plain]}}
    cars, total = parse_listing_page(page({"props": [action]}))
    assert total is None and [c.id for c in cars] == [7, 8]
    assert (cars[0].brand_slug, cars[0].model_slug, cars[0].price, cars[0].km) == ("", "", None, None)
    assert (cars[1].brand_slug, cars[1].model_slug) == ("", "")


@pytest.mark.parametrize("url, site, city", [
    ("https://dubai.dubizzle.com/motors/used-cars/ferrari/roma/2026/1/1/x/", "Dubai", "dubai"),
    ("https://abudhabi.dubizzle.com/motors/used-cars/ferrari/roma/2026/1/1/x/", "Abu Dhabi", "abudhabi"),
    ("https://sharjah.dubizzle.com/motors/x/", None, "sharjah"),
    ("https://uae.dubizzle.com/motors/x/", "Abu Dhabi", "abudhabi"),
    ("https://example.test/car", "Abu Dhabi", "abudhabi"),
    ("https://example.test/car", None, ""),
    ("", {"en": 5}, ""),
])
def test_city_comes_from_the_listing_address_or_the_site_field(url, site, city):
    raw = hit(1, "OW")
    raw["absolute_url"] = {"en": url}
    if site is not None:
        raw["site"] = site if isinstance(site, dict) else {"en": site, "ar": "x", "id": 2}
    assert car_from_hit(raw).city == city


def test_models_come_from_the_filters_of_the_page():
    options = [
        {"value": "motors/used-cars/porsche/911", "label": {"en": "911", "ar": "٩١١"}},
        {"value": "motors/used-cars/porsche/carrera-gt", "label": {"en": "Carrera GT"}},
        {"value": "motors/used-cars/porsche/911/turbo", "label": {"en": "Turbo"}},
        {"value": "motors/used-cars/ferrari/roma", "label": {"en": "Roma"}},
        {"value": "motors/used-cars/porsche/<b>", "label": {"en": "Bad"}},
        {"value": "motors/used-cars/porsche/empty", "label": {"en": " "}}]
    data = page_data(page({"props": {"actions": [
        {"type": "listings/fetchListingDataForQuery/fulfilled", "payload": {"hits": []}},
        {"type": "filters/definition/fulfilled", "payload": {"filters": {"category": {"widgets": [
            {"deselect_option": {"value": "motors/used-cars/porsche", "label": {"en": "All in Porsche"}},
             "options": options}]}}}}]}}))
    assert models_from(data, "porsche") == ("Porsche", [("911", "911"), ("carrera-gt", "Carrera GT")])
    assert models_from(data, "bugatti") == ("", [])
