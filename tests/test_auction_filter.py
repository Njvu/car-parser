"""Filter of the "Auctions" tab ("auc" in the settings): checks, choice of lots, saving through the API."""
import json
import time
from dataclasses import replace
from pathlib import Path

import pytest

from carbot.auction_sources import copart, iaai
from carbot.auctions import AUCTION_SOURCES, LIVE_WINDOW, US_STATES, Lot, damage_kind, lot_state
from carbot.prefs import (AUC_KEYS, AucFilter, Prefs, PrefsError, auction_filter, auction_summary, dump, load, lot_aed,
                          lot_matches, lot_model, lot_soon, parse_prefs, summary, to_wire)
from carbot.user import User
from carbot.webapi import WebApi, state_counts
from helpers import NOW, dumps

FIXTURES = Path(__file__).parent / "fixtures" / "auctions"
DAY = 24 * 3600
USD = 3.6725
LISTINGS = {"b": {"ferrari": "*", "porsche": {"only": ["911", "cayenne"]}}, "my": ["porsche", "ferrari", "bugatti"],
            "ym": {"porsche/911": [2015, None]}}
LIMITS = ("price_min", "price_max", "year_min", "year_max", "km_min", "km_max")


def lot(lot_id="1", brand="porsche", source="copart", **kw):
    return Lot(source=source, lot_id=lot_id, brand_slug=brand, title=kw.pop("title", ""), **kw).wire()


def filt(catalog, **auc):
    return parse_prefs({**LISTINGS, "auc": {"ym": {}, **auc}}, catalog).auc


# ---------- parsing ----------

def test_without_a_filter_auctions_follow_the_listings(catalog):
    prefs = parse_prefs(LISTINGS, catalog)
    auc = prefs.auc
    assert auc.brands == prefs.brands and auc.mine == ("porsche", "ferrari", "bugatti") and auc.years == prefs.years
    assert [getattr(auc, name) for name in LIMITS] == [None] * 6 and auc.sources == set(AUCTION_SOURCES)
    assert (auc.damage, auc.buy_now, auc.states, auc.when) == ("any", False, frozenset(), "any")
    assert tuple(to_wire(prefs)["auc"]) == AUC_KEYS and load(dump(prefs), catalog) == prefs
    assert parse_prefs({**LISTINGS, "auc": None}, catalog) == prefs

    part = parse_prefs({**LISTINGS, "auc": {"pmax": 500_000, "src": ["iaai"], "dmg": None, "st": None}}, catalog).auc
    assert (part.brands, part.years, part.mine) == (prefs.brands, prefs.years, prefs.mine)
    assert part.price_max == 500_000 and part.sources == {"iaai"} and part.damage == "any"
    bare = Prefs(brands={"ferrari": ("*", frozenset())}, mine=("ferrari",))
    assert auction_filter(bare) == AucFilter(brands=bare.brands, mine=("ferrari",))


def test_own_filter(catalog):
    prefs = parse_prefs({**LISTINGS, "auc": {
        "my": ["bugatti", "lada", "bugatti"], "b": {"bugatti": {"only": ["divo", "nope"]}, "ferrari": {"except": []}},
        "ym": {"bugatti/divo": [2019, 2022], "bugatti/chiron": [2020, None], "porsche/911": [2015, None]},
        "pmin": 100_000, "pmax": 2_000_000, "ymin": 2010, "ymax": 2024, "kmin": 0, "kmax": 50_000,
        "src": ["iaai", "manheim", "iaai"], "dmg": "noserious", "bn": True, "st": ["tx", " CA", "TX", "DC"],
        "when": "3d"}}, catalog)
    auc = prefs.auc
    assert auc.brands == {"ferrari": ("*", frozenset()), "bugatti": ("only", frozenset({"divo"}))}
    assert auc.mine == ("bugatti", "ferrari") and auc.years == {"bugatti/divo": (2019, 2022)}
    assert [getattr(auc, name) for name in LIMITS] == [100_000, 2_000_000, 2010, 2024, 0, 50_000]
    wire = to_wire(prefs)["auc"]
    assert [wire[k] for k in ("src", "dmg", "bn", "st", "when")] == [["iaai"], "noserious", True, ["CA", "DC", "TX"], "3d"]
    assert prefs.brands["porsche"] == ("only", frozenset({"911", "cayenne"})) and load(dump(prefs), catalog) == prefs

    def sources(src):
        return parse_prefs({"auc": {"src": src}}, catalog).auc.sources

    assert sources([]) == frozenset() and sources(["manheim"]) == set(AUCTION_SOURCES)
    assert len(US_STATES) == 51


@pytest.mark.parametrize("bad, code", [
    ("all", "err_auc"), ([], "err_auc"), (5, "err_auc"), (True, "err_auc"),
    ({"b": []}, "err_brands"), ({"b": {"ferrari": "all"}}, "err_rule"),
    ({"b": {"ferrari": {"only": "roma"}}}, "err_rule_list"), ({"my": "ferrari"}, "err_my"),
    ({"ym": []}, "err_ym"), ({"ym": {"porsche/911": [2020]}}, "err_ym_years"),
    ({"ym": {"porsche/911": [2022, 2020]}}, "err_ym_order"),
    ({"pmin": 10, "pmax": 5}, "err_price_order"), ({"ymin": 2023, "ymax": 2020}, "err_year_order"),
    ({"kmin": 10, "kmax": 5}, "err_km_order"), ({"pmin": -1}, "err_number"), ({"ymax": 1900}, "err_number"),
    ({"kmax": "100"}, "err_number"), ({"ymin": True}, "err_number"),
    ({"src": "copart"}, "err_auc_src"), ({"src": [1]}, "err_auc_src"), ({"src": ["copart"] * 51}, "err_auc_src"),
    ({"dmg": "clean"}, "err_choice"), ({"dmg": ["light"]}, "err_choice"), ({"bn": "yes"}, "err_flag"),
    ({"bn": 1}, "err_flag"), ({"st": "CA"}, "err_auc_st"), ({"st": ["CA", "PR"]}, "err_auc_st"),
    ({"st": ["California"]}, "err_auc_st"), ({"st": [1]}, "err_auc_st"), ({"st": ["CA"] * 101}, "err_auc_st"),
    ({"when": "1h"}, "err_choice"), ({"when": 24}, "err_choice")])
def test_wrong_filter_is_refused_but_does_not_spoil_saved_settings(catalog, bad, code):
    with pytest.raises(PrefsError) as caught:
        parse_prefs({**LISTINGS, "auc": bad}, catalog)
    assert caught.value.code == code and caught.value.text("ru") != caught.value.text("en")
    # broken only in this part: the rest of the saved settings stays
    assert load(dumps({**LISTINGS, "cur": "USD", "auc": bad}), catalog) == \
        parse_prefs({**LISTINGS, "cur": "USD"}, catalog)


def test_errors_name_the_field(catalog):
    for bad, start in [({"pmax": -5}, "auc.pmax: must be a whole number"), ({"bn": "yes"}, "auc.bn: must be true"),
                       ({"dmg": "x"}, "auc.dmg: allowed values are any, noserious, light, none"),
                       ({"when": "1h"}, "auc.when: allowed values are any, 24h, 3d, 7d"),
                       ({"st": ["ZZ"]}, "auc.st: must be a list of US states")]:
        with pytest.raises(PrefsError, match=start):
            parse_prefs({"auc": bad}, catalog)


# ---------- which lots pass ----------

def test_models(catalog):
    only = filt(catalog, b={"porsche": {"only": ["911"]}})
    assert lot_matches(only, lot(model="911"), catalog)
    assert lot_matches(only, lot(title="2021 PORSCHE 911 CARRERA S"), catalog)  # the model is only in the title
    for other in (lot(model="CAYENNE"), lot(model="MACAN"), lot(brand="ferrari", model="ROMA")):
        assert not lot_matches(only, other, catalog)
    skip = filt(catalog, b={"porsche": {"except": ["cayenne"]}})
    assert lot_matches(skip, lot(model="MACAN"), catalog) and not lot_matches(skip, lot(model="Cayenne"), catalog)
    whole = filt(catalog, b={"porsche": "*"})
    assert lot_matches(whole, lot(), catalog) and lot_matches(whole, Lot("iaai", "9", "porsche", "x"), catalog)
    assert not lot_matches(whole, "garbage", catalog)
    cache = {}
    assert lot_model(catalog, lot(title="2019 Porsche Cayenne Turbo"), cache) == "cayenne" and len(cache) == 1


def test_years_price_and_mileage(catalog):
    def fits(filter_, **kw):
        return lot_matches(filt(catalog, b={"porsche": "*"}, **filter_), lot(**kw), catalog)

    years = {"ym": {"porsche/911": [2018, None]}, "ymin": 2020, "ymax": 2022}
    assert fits(years, model="911", year=2018) and fits(years, model="911", year=2025)
    assert not fits(years, model="911", year=2017) and not fits(years, model="Cayenne", year=2018)
    assert fits(years, model="Cayenne", year=2021) and not fits(years, model="Cayenne")

    limit = round(20_000 * USD)
    assert fits({"pmax": limit}, bid=19_000) and not fits({"pmax": limit}, bid=21_000)
    assert not fits({"pmax": limit}, buy_now=25_000) and fits({"pmax": limit})  # no price yet is not too expensive
    assert not fits({"pmin": limit}) and fits({"pmin": limit}, buy_now=30_000) and not fits({"pmin": limit}, bid=5_000)
    assert lot_aed(lot(bid=0, buy_now=50_000)) == round(50_000 * USD) and lot_aed(lot()) is None
    assert lot_aed(lot(bid=1_000_000, currency="JPY"), catalog.rates) == round(1_000_000 * catalog.rates["JPY"])
    assert lot_aed(lot(bid=100, currency="XYZ")) is None

    km = {"kmin": 1_000, "kmax": 50_000, "src": ["iaai"]}
    assert fits(km, source="iaai", km=20_000) and not fits(km, source="copart", km=20_000)
    assert not any(fits(km, source="iaai", km=value) for value in (500, 60_000, None))
    assert not fits({"src": []}, model="911")


@pytest.mark.parametrize("damage, kind", [
    ("Side", "other"), ("Minor Dent/Scratches", "light"), ("Water/Flood", "serious"), ("Left & Right Side", "other"),
    ("Total Burn", "serious"), ("FRONT END", "other"), ("Mechanical", "other"), ("Undercarriage", "other"),
    ("Burn - Engine", "serious"), ("Fire", "serious"), ("Salt Water", "serious"), ("Rollover", "serious"),
    ("Biohazard/Chemical", "serious"), ("All Over", "serious"), ("Stripped", "serious"), ("Frame Damage", "serious"),
    ("Normal Wear & Tear", "none"), ("Hail", "light"), ("VANDALISM", "light"), ("", "none"), ("No Damage", "none"),
    (None, "none"), ("Electrical", "other")])
def test_damage(catalog, damage, kind):
    assert damage_kind(damage) == kind
    passed = [d for d in ("any", "noserious", "light", "none")
              if lot_matches(filt(catalog, b={"porsche": "*"}, dmg=d), lot(damage=damage), catalog)]
    assert passed == {"serious": ["any"], "other": ["any", "noserious"], "light": ["any", "noserious", "light"],
                      "none": ["any", "noserious", "light", "none"]}[kind]


def test_states():
    lots = copart.parse(json.loads((FIXTURES / "copart" / "search.json").read_text(encoding="utf-8")), "ferrari", 0)
    lots += iaai.parse((FIXTURES / "iaai" / "porsche.html").read_text(encoding="utf-8"), "porsche", 0)
    assert [lot_state(x.location) for x in lots] == ["CO", "CT", "FL", "FL", "NJ", "CA", "CA", "AK"]
    for text, code in [("CA \u2014 Los Angeles", "CA"), ("TX \u2013 Houston", "TX"), ("NY - NEWBURGH", "NY"),
                       ("fl-Miami", "FL"), ("West Palm Beach (Florida)", "FL"), ("Dallas, TX 75201", "TX"),
                       ("Seattle, WA 98101-1234", "WA"), ("Washington, District of Columbia", "DC"),
                       ("Kansas City, Missouri", "MO"), ("  Saint   Louis ,  mo ", "MO"), ("Texas", "TX"), ("CA", "CA"),
                       ("", ""), ("Los Angeles", ""), ("Toronto, ON", ""), ("San Juan, Puerto Rico", ""),
                       ("XX - City", ""), ("Calgary (Alberta)", ""), (None, ""), (5, "")]:
        assert lot_state(text) == code, text


def test_state_and_buy_now_filters(catalog):
    auc = filt(catalog, b={"porsche": "*"}, st=["FL", "NJ"])
    seen = [lot_matches(auc, lot(location=x), catalog)
            for x in ("Miami South, FL", "Englishtown, New Jersey", "Santa Clarita, CA", "", "Toronto, ON")]
    assert seen == [True, True, False, False, False]
    auc = filt(catalog, b={"porsche": "*"}, bn=True)
    assert lot_matches(auc, lot(bid=1_000, buy_now=9_000), catalog)
    assert not any(lot_matches(auc, x, catalog) for x in (lot(bid=25_000), lot(buy_now=0), lot()))


def test_time_of_the_sale(catalog):
    def seen(sale_at):
        one = lot(model="911", sale_at=sale_at)
        return [w for w in ("any", "24h", "3d", "7d")
                if lot_matches(filt(catalog, b={"porsche": "*"}, when=w), one, catalog, now=NOW)]

    every = ["any", "24h", "3d", "7d"]
    assert seen(NOW + DAY) == seen(NOW) == seen((NOW + 600) * 1000) == every
    assert seen(NOW - LIVE_WINDOW + 60) == every  # the sale is running
    assert seen(NOW + DAY + 1) == ["any", "3d", "7d"] and seen(NOW + 3 * DAY + 1) == ["any", "7d"]
    assert seen(NOW + 7 * DAY + 1) == seen(NOW - LIVE_WINDOW) == seen(0) == seen(None) == ["any"]
    assert lot_soon({"sale_at": int(time.time()) + 3600}, "24h") and not lot_soon({}, "7d")


# ---------- summary ----------

def test_summary(catalog):
    same = parse_prefs(LISTINGS, catalog)
    assert "Аукционы: марки как в объявлениях" in summary(same, catalog)
    assert auction_summary(parse_prefs({}, catalog), catalog) == "Аукционы: ничего не выбрано"
    own = parse_prefs({**LISTINGS, "cur": "USD", "auc": {
        "b": {"bugatti": "*", "porsche": {"only": ["911"]}}, "src": ["copart"], "pmax": round(50_000 * USD),
        "ymin": 2015, "dmg": "noserious", "bn": True, "st": ["TX", "CA"], "when": "3d"}}, catalog)
    assert auction_summary(own, catalog) == (
        "Аукционы: Bugatti (все модели), Porsche (1 из 5); только Copart; штаты: CA, TX; цена до $50 000, "
        "год от 2015, без серьёзных повреждений, только «купить сразу», торги в ближайшие 3 дня")
    states = frozenset({"WA", "TX", "NY", "NJ", "FL", "CA", "AZ", "AL"})
    english = replace(own, lang="en", auc=replace(own.auc, sources=frozenset(), states=states, damage="light",
                                                  when="24h", buy_now=False, year_min=None))
    assert auction_summary(english, catalog) == (
        "Auctions: Bugatti (all models), Porsche (1 of 5); no auctions selected; states: AL, AZ, CA, FL, NJ, NY +2; "
        "price up to $50 000, light damage only, sale within 24 h")


# ---------- API ----------

LOTS = [
    Lot("copart", "p911", "porsche", "2020 PORSCHE 911", model="911", year=2020, km=10_000, bid=60_000,
        sale_at=NOW + 600, location="Denver South, CO", damage="Side"),
    Lot("iaai", "pcay", "porsche", "2016 PORSCHE CAYENNE", model="CAYENNE", year=2016, buy_now=20_000,
        sale_at=NOW + 1200, location="Englishtown, New Jersey", damage="Minor Dent/Scratches"),
    Lot("copart", "pmac", "porsche", "2021 PORSCHE MACAN", model="MACAN", year=2021, sale_at=NOW + 2 * DAY,
        location="Miami South, FL", damage="Water/Flood"),
    Lot("copart", "old911", "porsche", "2010 PORSCHE 911", model="911", year=2010, bid=15_000, buy_now=30_000,
        sale_at=NOW + 5 * DAY, location="Miami North, FL", damage="Total Burn"),
    Lot("iaai", "roma", "ferrari", "2022 FERRARI ROMA", model="ROMA", year=2022, bid=150_000, sale_at=NOW - 3600,
        location="Santa Clarita, CA"),
    Lot("copart", "chiron", "bugatti", "2019 BUGATTI CHIRON", model="CHIRON", year=2019, damage="Rear"),
]
EVERY = {"b": {"porsche": "*", "ferrari": "*", "bugatti": "*"}, "ym": {}}
OWN = {"host": "127.0.0.1:8080", "content-type": "application/json"}


@pytest.fixture
def api(tmp_path, store, catalog):
    user = User(store, catalog)
    user.save(dumps({**LISTINGS, "cur": "USD", "paused": True, "auc": {}}))
    store.keep_lots(LOTS, now=NOW - 60)
    return WebApi(user, tmp_path, clock=lambda: NOW)


async def post(api, body, target="/api/auc"):
    reply = await api.handle("POST", target, OWN, body if isinstance(body, bytes) else dumps(body).encode())
    return reply.status, json.loads(reply.body)


async def pick(api, auc):
    """Saves the filter -> lots of the list and numbers of lots by state. All counters must agree."""
    status, answer = await post(api, {"auc": auc})
    assert status == 200, answer
    data = json.loads((await api.handle("GET", "/api/auctions", OWN)).body)
    me = json.loads((await api.handle("GET", "/api/me", OWN)).body)
    assert data["count"] == answer["auctions"] == me["auctions"] == len(data["items"])
    return [i["lot_id"] for i in data["items"]], " ".join(f"{s['code']}{s['count']}" for s in data["states"])


@pytest.mark.asyncio
async def test_saving_the_filter_keeps_the_other_settings(api):
    before = to_wire(api.user.prefs())
    status, answer = await post(api, {"auc": {"b": {"bugatti": "*"}, "src": ["copart"]}})
    after = to_wire(api.user.prefs())
    assert status == 200 and answer["ok"] is True and answer["prefs"] == after and answer["auctions"] == 1
    assert {**after, "auc": 0} == {**before, "auc": 0} and after["cur"] == "USD" and after["paused"] is True
    assert after["auc"]["b"] == {"bugatti": "*"} and after["auc"]["src"] == ["copart"]
    assert after["auc"]["my"] == ["porsche", "ferrari", "bugatti"]

    status, answer = await post(api, {**{k: v for k, v in after.items() if k != "auc"}, "cur": "AED"}, "/api/prefs")
    assert status == 200 and answer["prefs"]["cur"] == "AED" and answer["prefs"]["auc"] == after["auc"]


@pytest.mark.asyncio
async def test_lots_and_states_follow_the_filter(api):
    assert (await pick(api, {}))[0] == ["roma", "p911", "pcay"]  # as in the listings
    states = "FL2 CA1 CO1 NJ1"
    for auc, lots, counts in [
            ({}, ["roma", "p911", "pcay", "pmac", "old911", "chiron"], states),
            # the list of states ignores the chosen ones, a chosen state without lots is at the end
            ({"st": ["FL", "TX"]}, ["pmac", "old911"], states + " TX0"),
            ({"dmg": "noserious"}, ["roma", "p911", "pcay", "chiron"], "CA1 CO1 NJ1"),
            ({"dmg": "light"}, ["roma", "pcay"], "CA1 NJ1"), ({"dmg": "none"}, ["roma"], "CA1"),
            ({"bn": True}, ["pcay", "old911"], "FL1 NJ1"), ({"when": "24h"}, ["roma", "p911", "pcay"], "CA1 CO1 NJ1"),
            ({"when": "3d"}, ["roma", "p911", "pcay", "pmac"], "CA1 CO1 FL1 NJ1"),
            ({"when": "7d"}, ["roma", "p911", "pcay", "pmac", "old911"], states),
            ({"st": ["FL"], "dmg": "noserious"}, [], "CA1 CO1 NJ1 FL0"),
            ({"src": ["iaai"], "pmax": round(30_000 * USD)}, ["pcay"], "NJ1")]:
        assert await pick(api, {**EVERY, **auc}) == (lots, counts), auc


@pytest.mark.asyncio
async def test_wrong_filter_changes_nothing(api):
    before = api.user.saved
    for body in (b"{", b"\xff", b"[]", b"{}", b"", {"auc": None}, {"auc": [1]}, {"auc": {"pmin": 10, "pmax": 5}},
                 {"auc": {"src": "iaai"}}, {"auc": {"st": ["ZZ"]}}, b"[" * 10_000, b" " * 20_000):
        status, answer = await post(api, body)
        assert status == 400 and answer["error"] == "prefs" and answer["message"], body
    assert (await post(api, {"auc": {"pmin": 10, "pmax": 5}}))[1]["message"] == "цена «от» больше цены «до»"
    assert api.user.saved == before


def test_state_counts():
    lots = [("CA", {}), ("TX", {}), ("", {}), ("TX", {}), ("AZ", {})]
    assert state_counts(lots) == [{"code": "TX", "count": 2}, {"code": "AZ", "count": 1}, {"code": "CA", "count": 1}]
    assert state_counts([], {"NV", "AK"}) == [{"code": "AK", "count": 0}, {"code": "NV", "count": 0}]
