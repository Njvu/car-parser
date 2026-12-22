"""Catalog of brands and models: the file, the first list of models, spare models, names from other sites."""
import json
from dataclasses import replace

import pytest

from carbot.brand_models import FALLBACK_MODELS
from carbot.brands import DEFAULT_BRANDS, MAKES
from carbot.catalog import MODELS_MAX, SEED_FILE, Catalog
from carbot.main import WEBAPP
from carbot.money import CURRENCIES, FALLBACK

# Models as dubizzle names them
DUBIZZLE_MODELS = {
    "ferrari": ["355", "360", "458", "488", "599", "599gtb", "812", "ferrari-456", "ferrari-enzo", "gtc4-lusso",
                "gtc4-lusso-t", "laferrari", "roma", "sf90-stradale", "other"],
    "rolls-royce": ["dawn", "wraith", "spectre", "silver-spur", "silver-seraph", "silver-shadow", "ghost", "phantom",
                    "corniche", "cullinan", "other"],
    "porsche": ["356", "718", "911", "918", "928", "boxster", "cayenne", "cayman", "macan", "panamera", "taycan"],
    "mclaren": ["720s", "750s", "artura", "gt", "gts", "senna", "p1"],
    "mercedes-benz": ["s-class", "g-class", "gle-class", "amg", "sl-class", "other"],
    "bmw": ["m2", "m3", "m4", "m5", "m8", "x5-m", "x6-m", "xm", "7-series", "8-series", "i7", "x7"],
    "audi": ["r8", "rs6", "rs7", "rs-q8", "e-tron-gt", "q8"],
    "cadillac": ["escalade", "ct5-v", "lyriq"],
    "volvo": ["xc90", "xc60", "ex90"],
    "jaguar": ["f-type", "f-pace", "xj", "i-pace"],
    "lexus": ["rx-series", "lx-series"],
    "bentley": ["bentayga", "continental-gt", "flying-spur", "mulsanne", "arnage"],
}


@pytest.fixture
def real(tmp_path):
    cat = Catalog(tmp_path / "real.json", list(DUBIZZLE_MODELS))
    for brand, slugs in DUBIZZLE_MODELS.items():
        cat.learn(brand, "", [(s, s.upper()) for s in slugs])
    return cat


# ---------- the file ----------

def test_file_gets_a_new_version_only_when_something_changed(catalog):
    assert catalog.save() and catalog.version == 1 and not catalog.save()
    doc = json.loads(catalog.path.read_text(encoding="utf-8"))
    assert [(b["slug"], b["default"], len(b["models"])) for b in doc["brands"]] == [
        ("ferrari", True, 3), ("bugatti", True, 2), ("porsche", False, 5), ("lamborghini", False, 2)]
    assert doc["rates"]["USD"] == 3.6725 and not catalog.path.with_suffix(".tmp").exists()

    again = Catalog(catalog.path, ["ferrari"], extra=["porsche"], sites=["dubizzle", "encar", "mobilede"])
    assert again.version == 1 and list(again.brands["ferrari"].models) == ["roma", "sf90-stradale", "f40"]
    assert again.learn("ferrari", "Ferrari", [("f80", "F80"), ("roma", "Roma")])  # models of the site go first
    assert list(again.brands["ferrari"].models) == ["f80", "roma", "sf90-stradale", "f40"]
    assert again.save() and again.version == 2 and not again.learn("lada", "Lada", [("niva", "Niva")])


@pytest.mark.parametrize("text", ["", "{", "[]", '{"brands": 5}', '{"brands": [{"slug": "ferrari", "models": [1]}]}'])
def test_broken_file_is_not_a_problem(tmp_path, text):
    path = tmp_path / "catalog.json"
    path.write_text(text, encoding="utf-8")
    cat = Catalog(path, ["ferrari"])
    assert cat.brands["ferrari"].models == {} and cat.save() and json.loads(path.read_text(encoding="utf-8"))["version"]


def test_document_for_the_app(catalog):
    catalog.rates = {**FALLBACK, "KRW": 0.00251234567}
    doc = catalog.document()
    assert list(doc["rates"]) == [c for c in CURRENCIES if c != "AED"] and doc["rates"]["KRW"] == 0.00251235
    assert doc["cities"] == [{"slug": "dubai", "name": "Дубай", "nameEn": "Dubai"},
                             {"slug": "abudhabi", "name": "Абу-Даби", "nameEn": "Abu Dhabi"}]
    encar = doc["sites"][1]
    assert encar == {"key": "encar", "name": "Encar", "country": "Корея", "countryEn": "Korea", "currency": "KRW"}
    assert catalog.save()
    catalog.rates["JPY"] = 0.0231
    assert catalog.save() and catalog.version == 2  # new rates are a change too


def test_date_of_the_catalog_is_the_day_of_its_last_change(catalog):
    catalog.save()
    catalog.updated = "2020-01-01"
    catalog.rates["JPY"] = 0.0231
    assert catalog.save() and catalog.document()["updated"] == "2020-01-01"  # new rates do not make the lists fresher
    again = Catalog(catalog.path, ["ferrari", "bugatti"], extra=["porsche", "lamborghini"],
                    sites=["dubizzle", "encar", "mobilede"])
    assert again.document()["updated"] == "2020-01-01"
    again.add_model("ferrari", "f80", "F80")
    assert again.save() and again.document()["updated"] > "2020-01-01"


def test_brands_of_the_first_start_and_the_rest(tmp_path):
    cat = Catalog(tmp_path / "c.json", ["ferrari", "porsche"], extra=["lamborghini", "ferrari", "Bad Slug!"],
                  names={"lamborghini": "Lambo"})
    assert [(b.slug, b.default) for b in cat.brands.values()] == [("ferrari", True), ("porsche", True),
                                                                  ("lamborghini", False)]
    assert cat.defaults() == ["ferrari", "porsche"] and cat.brands["lamborghini"].name == "Lambo"
    full = Catalog(tmp_path / "full.json", DEFAULT_BRANDS, extra=list(MAKES))
    assert full.defaults() == DEFAULT_BRANDS and list(full.brands) == list(MAKES)


def test_models_are_known_before_the_first_visit_to_the_sites(tmp_path):
    def fresh():
        return Catalog(tmp_path / "data" / "catalog.json", DEFAULT_BRANDS, extra=list(MAKES), seed=SEED_FILE)

    cat = fresh()
    cat.fill_up()
    assert all(item.models for item in cat.brands.values()) and "911" in cat.brands["porsche"].models
    assert cat.fill_up() == 0 and cat.save()
    cat.brands["ferrari"].models = {"roma": "Roma"}
    cat.save()
    assert list(fresh().brands["ferrari"].models) == ["roma"]  # the seed is only for the first start


def test_program_does_not_write_into_the_folder_of_the_app(runner):
    before = {p.name: p.stat().st_mtime_ns for p in WEBAPP.iterdir()}
    runner.catalog.add_model("ferrari", "f80", "F80")
    runner.catalog.save()
    assert WEBAPP not in runner.catalog.path.parents
    assert {p.name: p.stat().st_mtime_ns for p in WEBAPP.iterdir()} == before


# ---------- adding models ----------

def test_add_model_refuses_repeats_and_bad_names(catalog):
    models = catalog.brands["lamborghini"].models
    assert catalog.add_model("lamborghini", "urus", "  Urus  ") and list(models.items())[-1] == ("urus", "Urus")
    assert not catalog.add_model("lamborghini", "urus", "Urus Performante")
    for bad in ("Bad Slug", "-urus", "", "urus!", "x" * 65, "уруc"):
        assert not catalog.add_model("lamborghini", bad, "Something")
    assert not catalog.add_model("lada", "niva", "Niva")
    assert catalog.add_model("lamborghini", "revuelto", "R" * 100) and len(models["revuelto"]) == 60
    for i in range(MODELS_MAX - len(models)):
        assert catalog.add_model("lamborghini", f"m-{i}", f"M {i}")
    assert not catalog.add_model("lamborghini", "one-more", "One more")


def test_known_model_compares_whole_words_from_the_start(real):
    for brand, slug, name in [("bmw", "x5", "X5"), ("bmw", "x6", "X6"), ("audi", "s6", "S6"), ("audi", "sq8", "SQ8"),
                              ("audi", "e-tron", "e-tron"), ("cadillac", "ct5", "CT5"), ("volvo", "s90", "S90"),
                              ("jaguar", "xj220", "XJ220"), ("rolls-royce", "silver-wraith", "Silver Wraith"),
                              ("rolls-royce", "silver-dawn", "Silver Dawn"), ("mclaren", "solus-gt", "Solus GT"),
                              ("porsche", "959", "959")]:
        assert not real.knows(brand, slug, name), name
    for brand, slug, name in [("ferrari", "enzo", "Enzo"), ("ferrari", "gtc4lusso", "GTC4Lusso"),
                              ("ferrari", "f355", "F355"), ("ferrari", "roma-spider", "Roma Spider"),
                              ("ferrari", "812-gts", "812 GTS"), ("mercedes-benz", "g63", "G 63 AMG"),
                              ("rolls-royce", "cullinan-black-badge", "Cullinan Black Badge"),
                              ("mercedes-benz", "amg-gt", "AMG GT"), ("bmw", "x5-m-competition", "X5 M Competition"),
                              ("lexus", "rx", "RX"), ("porsche", "918-spyder", "918 Spyder")]:
        assert real.knows(brand, slug, name), name
    real.add_model("bmw", "ix", "iX")
    assert not real.knows("bmw", "ix1", "iX1")


def test_spare_models_are_added_but_versions_and_other_spellings_are_not(real):
    real.fill_up()
    models = {brand: set(item.models) for brand, item in real.brands.items()}
    assert {"x1", "x3", "x5", "x6", "ix", "ix1", "ix3"} <= models["bmw"] and "959" in models["porsche"]
    assert {"s6", "s7", "sq8", "e-tron", "a6"} <= models["audi"] and "xj220" in models["jaguar"]
    assert {"silver-wraith", "silver-ghost", "silver-dawn", "boat-tail", "droptail"} <= models["rolls-royce"]
    assert not {"x3-m", "x4-m"} & models["bmw"] and "amg-gt" not in models["mercedes-benz"]
    assert not {"roma-spider", "enzo", "gtc4lusso", "f355"} & models["ferrari"]
    assert list(real.brands["cadillac"].models)[:3] == ["escalade", "ct5-v", "lyriq"]  # the site first
    assert real.fill_up() == 0


def test_brand_without_models_gets_the_whole_spare_list(tmp_path):
    cat = Catalog(tmp_path / "c.json", ["pagani"])
    assert cat.fill_up() == len(FALLBACK_MODELS["pagani"]) and cat.brands["pagani"].models == dict(FALLBACK_MODELS["pagani"])


# ---------- names from other sites ----------

def test_cars_of_other_sites_land_on_the_right_model(real, runner, car):
    real.fill_up()
    runner.catalog = real
    sizes = {brand: len(item.models) for brand, item in real.brands.items()}
    for brand, model, specs, expected in [
            ("ferrari", "Enzo", "", "ferrari-enzo"), ("ferrari", "GTC4Lusso", "", "gtc4-lusso"),
            ("ferrari", "GTC4Lusso T", "", "gtc4-lusso-t"), ("ferrari", "F355", "Spider", "355"),
            ("bmw", "iX1", "xDrive30", "ix1"), ("bmw", "X5", "xDrive40i", "x5"), ("bmw", "M340i", "xDrive", ""),
            ("audi", "S6", "Avant", "s6"), ("jaguar", "XJ220", "", "xj220"), ("bmw", "Andere", "", ""),
            ("rolls-royce", "Silver Wraith", "", "silver-wraith"), ("mclaren", "Solus GT", "", "solus-gt"),
            ("rolls-royce", "La Rose Noire Droptail", "", "droptail"), ("rolls-royce", "Cullinan", "Black Badge", "cullinan"),
            ("mercedes-benz", "S 580", "4MATIC", "s-class"), ("mercedes-benz", "G 63 AMG", "", "g-class"),
            ("bentley", "Continental", "Flying Spur", "flying-spur"), ("lexus", "RX 350h", "", "rx-series")]:
        found = runner.model_of(brand, replace(car, model=model, specs=specs, site="autotrader"))
        assert found == expected, model
    assert {brand: len(item.models) for brand, item in real.brands.items()} == sizes


def test_unknown_old_model_becomes_a_model_of_its_own(real, runner, car):
    runner.catalog = real  # there is Silver Spur and Dawn, but no Silver Dawn
    old = replace(car, model="Silver Dawn", specs="", site="autotrader")
    assert runner.model_of("rolls-royce", old) == "silver-dawn"
    assert real.brands["rolls-royce"].models["silver-dawn"] == "Silver Dawn"


def test_name_of_the_brand_in_front_of_the_model_is_ignored(catalog):
    catalog.add_model("lamborghini", "urus", "Urus")
    assert catalog.model_slug("lamborghini", "LAMBORGHINI URUS S") == "urus"
    assert catalog.model_slug("lamborghini", "Lamborghini Huracán EVO") == "huracan"
    assert catalog.model_slug("lamborghini", "Lamborghini Revuelto") == ""
    rover = Catalog(catalog.path.with_name("rover.json"), ["land-rover"])
    assert rover.model_slug("land-rover", "Range Rover Sport") == ""  # no models yet
    rover.learn("land-rover", "Land Rover", [("range-rover", "Range Rover"), ("defender", "Defender")])
    assert rover.model_slug("land-rover", "Land Rover Range Rover Sport") == "range-rover"
    rover.add_model("land-rover", "range-rover-sport", "Range Rover Sport")
    assert rover.model_slug("land-rover", "Land Rover Range Rover Sport HSE") == "range-rover-sport"
    assert rover.model_slug("land-rover", "LAND ROVER Defender 110") == "defender"
