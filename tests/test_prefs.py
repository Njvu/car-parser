"""Settings from the app: checks, storage, filters for listings, summary."""
import json
from dataclasses import replace
from datetime import datetime

import pytest

from carbot.auctions import AUCTION_SOURCES
from carbot.catalog import Catalog
from carbot.money import CURRENCIES, FALLBACK
from carbot.prefs import (KEYS, MY_MAX, YEAR_MIN, YEARS_MAX, PrefsError, default_prefs, dump, load, matches,
                          parse_payload, parse_prefs, summary, to_wire)

LAST_YEAR = datetime.now().year + 1
STARTERS = ["ferrari", "bugatti"]


@pytest.fixture
def ferrari(car):
    return replace(car, brand_slug="ferrari", model_slug="sf90-stradale", seller_type="OW", city="dubai")


@pytest.fixture
def korean(ferrari):
    return replace(ferrari, site="encar", currency="KRW", price=50_000_000, price_aed=130_000, city="seoul",
                   specs="Korean Specs")


# ---------- parsing ----------

def test_defaults(catalog, ferrari):
    prefs = default_prefs(catalog)
    brands = {"ferrari": "*", "bugatti": "*"}
    empty = {"pmin": None, "pmax": None, "ymin": None, "ymax": None, "kmin": None, "kmax": None}
    assert to_wire(prefs) == {
        "v": 1, "cur": "AED", "lang": "ru", "paused": False, "drops": True, "my": STARTERS, "b": brands, "ym": {},
        **empty, "seller": "any", "gcc": False, "city": "any", "sites": ["dubizzle"],
        "auc": {"my": STARTERS, "b": brands, "ym": {}, **empty, "src": list(AUCTION_SOURCES), "dmg": "any", "bn": False,
                "st": [], "when": "any"}}
    assert tuple(to_wire(prefs)) == KEYS
    assert matches(prefs, ferrari, "ferrari") and not matches(prefs, ferrari, "porsche")
    assert load(None, catalog) == load("{broken", catalog) == load("[]", catalog) == prefs


def test_settings_are_checked_against_the_catalog(catalog):
    prefs = parse_payload(json.dumps({
        "v": 1, "cur": "USD", "drops": False, "b": {"ferrari": {"only": ["roma", "no-such", "f40"]},
                                                    "bugatti": {"except": ["divo"]}, "lada": "*"},
        "pmin": 100_000, "pmax": 900_000, "ymin": 2020, "kmax": 30_000, "seller": "owner", "gcc": True, "extra": 1,
    }), catalog)
    # "only" and "except" stay as they were chosen: a model that the catalog does not know fits only the second one
    assert prefs.brands == {"ferrari": ("only", frozenset({"roma", "f40"})), "bugatti": ("except", frozenset({"divo"}))}
    assert (prefs.currency, prefs.drops, prefs.seller, prefs.gcc) == ("USD", False, "owner", True)
    assert parse_payload(dump(prefs), catalog) == load(dump(prefs), catalog) == prefs

    every = parse_prefs({"b": {"ferrari": {"only": ["roma", "sf90-stradale", "f40"]}, "bugatti": {"only": ["x"]}}},
                        catalog)
    assert every.brands == {"ferrari": ("*", frozenset())}  # all models is "*", no models is off
    none = parse_prefs({"b": {"ferrari": {"except": []}, "bugatti": {"except": ["chiron", "divo"]}}}, catalog)
    assert none.brands == {"ferrari": ("*", frozenset())} and parse_prefs({}, catalog).brands == {}


@pytest.mark.parametrize("bad", [
    [], "text", {"v": 2}, {"cur": "RUB"}, {"cur": 1}, {"cur": "krw"}, {"paused": "yes"}, {"drops": 1}, {"gcc": None},
    {"b": []}, {"b": {"ferrari": "all"}}, {"b": {"ferrari": {"only": "roma"}}}, {"b": {"ferrari": {"only": [1]}}},
    {"b": {"ferrari": {"only": ["roma"], "except": ["f40"]}}}, {"b": {"ferrari": {"drop": ["roma"]}}},
    {"pmin": -1}, {"pmin": 1.5}, {"pmin": True}, {"pmax": "100"}, {"pmin": 10, "pmax": 5}, {"pmax": 10 ** 11},
    {"ymin": 1800}, {"ymin": 3000}, {"ymax": 1900}, {"ymax": "2020"}, {"ymin": 2023, "ymax": 2020},
    {"kmax": -5}, {"kmin": -1}, {"kmin": 10, "kmax": 5}, {"seller": "shop"}, {"seller": None}, {"city": 1},
    {"sites": "encar"}, {"sites": {}}, {"sites": ["encar", 1]},
    {"my": "ferrari"}, {"my": {"ferrari": True}}, {"my": [1]}, {"my": ["ferrari"] * (MY_MAX + 1)},
])
def test_wrong_settings_are_refused(catalog, bad):
    with pytest.raises(PrefsError) as caught:
        parse_prefs(bad, catalog)
    assert caught.value.text("ru") != caught.value.text("en") == str(caught.value)


@pytest.mark.parametrize("text", ["{", None, 5, "[" * 10_000, json.dumps({"b": {"ferrari": {"only": ["x" * 30] * 600}}})])
def test_broken_or_huge_text_is_refused(catalog, text):
    with pytest.raises(PrefsError):
        parse_payload(text, catalog)


def test_your_list_of_brands(catalog):
    def mine(**raw):
        return parse_prefs(raw, catalog).mine

    assert mine() == mine(my=None) == ("ferrari", "bugatti")
    assert mine(b={"lamborghini": "*", "bugatti": "*"}) == ("ferrari", "bugatti", "lamborghini")
    # order is kept, unknown brands and repeats are dropped, a switched on brand is always there
    assert mine(my=["lamborghini", "lada", "ferrari", "lamborghini", "Bad Slug"], b={"porsche": "*"}) == \
        ("lamborghini", "ferrari", "porsche")
    assert mine(my=[]) == ()


def test_sites_and_cities_that_are_gone_fall_back_to_the_default(catalog):
    assert parse_prefs({"sites": ["encar", "nope", "carsensor"]}, catalog).sites == {"encar"}
    assert to_wire(parse_prefs({"sites": ["encar", "dubizzle"]}, catalog))["sites"] == ["dubizzle", "encar"]
    assert parse_prefs({"sites": ["carsensor"]}, catalog).sites == {"dubizzle"}
    assert parse_prefs({"sites": []}, catalog).sites == frozenset()
    without = Catalog(catalog.path, ["ferrari"], sites=["autotrader", "encar"])
    assert parse_prefs({"sites": ["dubizzle"]}, without).sites == default_prefs(without).sites == {"encar"}
    assert [parse_prefs({"city": c}, catalog).city for c in ("dubai", "sharjah", "moscow")] == ["dubai", "any", "any"]


# ---------- years of single models ----------

def test_model_years_are_kept_only_for_chosen_models(catalog):
    prefs = parse_prefs({
        "b": {"ferrari": {"only": ["roma", "f40"]}, "porsche": {"except": ["cayenne"]}, "bugatti": "*"},
        "ym": {"ferrari/roma": [2020, 2023], "porsche/911": [None, 2015], "bugatti/divo": [YEAR_MIN, LAST_YEAR],
               "ferrari/sf90-stradale": [2021, None], "porsche/cayenne": [2018, None],  # not chosen
               "bugatti/veyron": [2019, 2024], "lamborghini/huracan": [2020, None], "ferrari": [2020, 2021],
               "ferrari/f40": [None, None]},
    }, catalog)
    assert prefs.years == {"ferrari/roma": (2020, 2023), "porsche/911": (None, 2015),
                           "bugatti/divo": (YEAR_MIN, LAST_YEAR)}
    assert list(to_wire(prefs)["ym"]) == ["bugatti/divo", "ferrari/roma", "porsche/911"]
    assert load(dump(prefs), catalog) == prefs


@pytest.mark.parametrize("bad", [
    [], 2020, None, {"ferrari/roma": [2024, 2020]}, {"ferrari/roma": [YEAR_MIN - 1, None]},
    {"ferrari/roma": [None, LAST_YEAR + 1]}, {"ferrari/roma": [True, None]}, {"ferrari/roma": [2020.0, None]},
    {"ferrari/roma": ["2020", None]}, {"ferrari/roma": [2020]}, {"ferrari/roma": [2020, 2021, 2022]},
    {"ferrari/roma": "2020-2021"}, {f"ferrari/m{i}": [2020, None] for i in range(YEARS_MAX + 1)}])
def test_wrong_model_years_are_refused(catalog, bad):
    with pytest.raises(PrefsError):
        parse_prefs({"b": {"ferrari": "*"}, "ym": bad}, catalog)


def test_model_years_win_over_the_general_ones(catalog, ferrari):
    def fits(prefs, **kw):
        return matches(prefs, replace(ferrari, **kw), "ferrari")

    prefs = parse_prefs({"b": {"ferrari": "*"}, "ymin": 2022, "ymax": 2025, "ym": {"ferrari/roma": [2015, 2018]}},
                        catalog)
    assert fits(prefs, model_slug="roma", year=2016) and not fits(prefs, model_slug="roma", year=2023)
    assert not fits(prefs, model_slug="roma", year=None)
    assert fits(prefs, year=2023) and not fits(prefs, year=2016)
    assert fits(prefs, model_slug="", year=2023) and not fits(prefs, model_slug="", year=2016)
    half = parse_prefs({"b": {"ferrari": "*"}, "ymax": 2020, "ym": {"ferrari/roma": [2019, None]}}, catalog)
    assert fits(half, model_slug="roma", year=2024) and not fits(half, year=2024)


# ---------- filters ----------

def test_filters(catalog, ferrari):
    def fits(car, **raw):
        return matches(parse_prefs({"b": {"ferrari": "*"}, **raw}, catalog), car, "ferrari")

    assert fits(ferrari) and fits(ferrari, pmin=1_000_000, pmax=1_000_000, gcc=True, seller="owner")
    for limits in ({"pmin": 1_000_001}, {"pmax": 999_999}, {"ymin": 2024}, {"ymax": 2022}, {"kmin": 10_201},
                   {"kmax": 10_199}, {"seller": "dealer"}, {"city": "abudhabi"}):
        assert not fits(ferrari, **limits), limits
    unknown = replace(ferrari, price=None, year=None, km=None, specs="American Specs", seller_type="DL", city="")
    assert fits(unknown) and fits(unknown, seller="dealer")
    for limits in ({"pmin": 1}, {"pmax": 10 ** 9}, {"ymin": 1990}, {"ymax": LAST_YEAR}, {"kmin": 0},
                   {"kmax": 10 ** 6}, {"gcc": True}, {"seller": "owner"}, {"city": "dubai"}):
        assert not fits(unknown, **limits), limits


def test_chosen_models(catalog, ferrari):
    only = parse_prefs({"b": {"ferrari": {"only": ["roma"]}}}, catalog)
    skip = parse_prefs({"b": {"ferrari": {"except": ["sf90-stradale"]}}}, catalog)
    roma, unknown = replace(ferrari, model_slug="roma"), replace(ferrari, model_slug="")
    assert [matches(only, c, "ferrari") for c in (ferrari, roma, unknown)] == [False, True, False]
    assert [matches(skip, c, "ferrari") for c in (ferrari, roma, unknown)] == [False, True, True]


def test_price_in_dirhams_for_every_site_but_city_and_specs_only_for_the_uae(catalog, ferrari, korean):
    raw = {"b": {"ferrari": "*"}, "sites": ["encar", "dubizzle"], "city": "dubai", "gcc": True}

    def fits(car, **more):
        return matches(parse_prefs({**raw, **more}, catalog), car, "ferrari")

    assert fits(korean, pmin=130_000, pmax=130_000) and fits(ferrari)
    assert not fits(korean, pmin=130_001) and not fits(korean, pmax=129_999)
    assert not fits(korean, sites=["dubizzle"]) and not fits(ferrari, sites=["encar"])
    assert not fits(replace(ferrari, city="abudhabi")) and not fits(replace(ferrari, specs="Korean Specs"))


# ---------- summary ----------

def test_summary(catalog):
    raw = {"cur": "USD", "paused": True, "drops": False, "pmin": 367_250, "ymin": 2021, "kmax": 50_000,
           "seller": "dealer", "gcc": True, "city": "dubai", "sites": ["dubizzle", "encar"],
           "b": {"ferrari": {"except": ["f40"]}, "bugatti": "*"}, "ym": {"ferrari/roma": [2021, 2024],
                                                                         "ferrari/sf90-stradale": [None, 2023]}}
    assert summary(parse_prefs(raw, catalog), catalog) == [
        "Марки: Ferrari (2 из 3), Bugatti (все модели)", "Годы моделей: Roma 2021-2024; SF90 Stradale до 2023",
        "Страны: ОАЭ (Дубай), Корея", "Валюта: USD",
        "Фильтры: цена от $100 000, год от 2021, пробег до 50 000 км, только от дилеров, только GCC (для ОАЭ)",
        "Аукционы: марки как в объявлениях", "Снижение цены: не сообщать", "⏸ Пауза: объявления не приходят"]
    assert summary(parse_prefs({**raw, "lang": "en"}, catalog), catalog) == [
        "Brands: Ferrari (2 of 3), Bugatti (all models)", "Model years: Roma 2021-2024; SF90 Stradale up to 2023",
        "Countries: UAE (Dubai), Korea", "Currency: USD",
        "Filters: price from $100 000, year from 2021, mileage up to 50 000 km, dealers only, GCC specs only (UAE)",
        "Auctions: same brands as in listings", "Price drop alerts: off", "⏸ Paused: no listings are sent"]
    empty = summary(parse_prefs({}, catalog), catalog)
    assert empty[0] == "Марки: ничего не выбрано" and "Фильтры: нет" in empty


def test_summary_of_a_single_site_has_only_the_city(tmp_path):
    uae = Catalog(tmp_path / "uae.json", ["ferrari"])
    assert "City: Abu Dhabi" in summary(parse_prefs({"lang": "en", "city": "abudhabi"}, uae), uae)
    assert "Город: вся страна" in summary(default_prefs(uae), uae)
    one_city = Catalog(tmp_path / "one.json", ["ferrari"], ["abudhabi", "atlantis"])
    assert one_city.cities == ["abudhabi"]
    assert not any(line.startswith("Город") for line in summary(default_prefs(one_city), one_city))


def test_summary_shows_the_price_as_it_was_typed(catalog):
    catalog.rates = {**FALLBACK, "KRW": 0.002534567, "JPY": 0.02437193, "CAD": 2.6543}
    for currency, typed, shown in [("KRW", 100_000_000, "100 000 000 ₩"), ("JPY", 10_000_000, "10 000 000 ¥"),
                                   ("CAD", 150_000, "C$150 000"), ("USD", 99_999, "$99 999")]:
        in_aed = round(typed * catalog.rates[currency])  # the app sends prices in dirhams
        prefs = parse_prefs({"cur": currency, "pmax": in_aed}, catalog)
        assert f"Фильтры: цена до {shown}" in summary(prefs, catalog)
    assert CURRENCIES == ("AED", "USD", "KRW", "JPY", "CAD")


def test_large_settings_are_stored_whole(tmp_path):
    big = Catalog(tmp_path / "big.json", ["ferrari"])
    big.learn("ferrari", "Ferrari", [(f"model-with-a-long-slug-{i:03d}", f"M{i}") for i in range(390)])
    half = parse_prefs({"b": {"ferrari": {"only": list(big.brands["ferrari"].models)[:195]}}, "paused": True}, big)
    assert len(dump(half)) > 8000 and load(dump(half), big) == half
