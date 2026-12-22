"""The spare list of models and how names from other sites are matched with it."""
import pytest

from carbot.brand_models import FALLBACK_MODELS
from carbot.brands import MAKES
from carbot.catalog import Catalog
from carbot.parser import SLUG


@pytest.fixture
def fallback_catalog(tmp_path):
    catalog = Catalog(tmp_path / "catalog.json", list(MAKES))
    for slug, models in FALLBACK_MODELS.items():
        catalog.brands[slug].models = dict(models)
    return catalog


def test_every_brand_has_a_list():
    assert list(FALLBACK_MODELS) == list(MAKES)
    for brand, models in FALLBACK_MODELS.items():
        assert models, brand


@pytest.mark.parametrize("brand", list(MAKES))
def test_models_are_valid(brand):
    models = FALLBACK_MODELS[brand]
    slugs = [slug for slug, _ in models]
    assert len(slugs) == len(set(slugs)), brand
    for slug, name in models:
        assert isinstance(slug, str) and SLUG.fullmatch(slug), (brand, slug)
        assert isinstance(name, str) and name.strip() == name and 0 < len(name) <= 60, (brand, slug)
    names = [name.lower() for _, name in models]
    assert len(names) == len(set(names)), brand


@pytest.mark.parametrize("brand, title, expected", [
    ("land-rover", "Range Rover Sport HSE", "range-rover-sport"),
    ("land-rover", "Range Rover", "range-rover"),
    ("mercedes-benz", "GLE 450 4MATIC", "gle-class"),
    ("mercedes-benz", "AMG GT 63", "amg-gt"),
    ("lexus", "RX 350h", "rx"),
    ("bmw", "X5 M Competition", "x5-m"),
    ("bmw", "5 Series", "5-series"),
    ("audi", "RS e-tron GT", "rs-e-tron-gt"),
    ("audi", "Q4 e-tron", "q4-e-tron"),
    ("porsche", "911 Carrera S", "911"),
    ("tesla", "Model 3", "model-3"),
    ("polestar", "Polestar 2", "2"),
    ("maybach", "62s", "62s"),
    ("lucid", "Air Grand Touring", "air"),
    ("genesis", "Electrified G80", "electrified-g80"),
    ("pagani", "Huayra Roadster BC", "huayra-roadster-bc"),
])
def test_other_sites_land_on_fallback_models(fallback_catalog, brand, title, expected):
    assert fallback_catalog.model_slug(brand, title) == expected


def test_old_and_coachbuilt_models_are_in_the_lists():
    rolls = dict(FALLBACK_MODELS["rolls-royce"])
    assert {"silver-wraith", "silver-ghost", "silver-dawn", "silver-cloud", "silver-spirit", "silver-spur",
            "silver-shadow", "corniche", "boat-tail", "droptail", "sweptail"} <= set(rolls)
    assert dict(FALLBACK_MODELS["mclaren"])["solus-gt"] == "Solus GT"
    assert dict(FALLBACK_MODELS["jaguar"])["xj220"] == "XJ220"


@pytest.mark.parametrize("brand, title, expected", [
    # another spelling of the same model
    ("ferrari", "Enzo", "ferrari-enzo"),
    ("ferrari", "Ferrari Enzo", "ferrari-enzo"),
    ("ferrari", "GTC4Lusso", "gtc4-lusso"),
    ("ferrari", "GTC4Lusso T", "gtc4-lusso"),
    ("ferrari", "F355 Spider", "355"),
    ("ferrari", "355 F1 Berlinetta", "355"),
    ("rolls-royce", "Boattail", "boat-tail"),
    # old models are not mixed up with new ones that share the last word
    ("rolls-royce", "Silver Wraith", "silver-wraith"),
    ("rolls-royce", "Silver Ghost", "silver-ghost"),
    ("rolls-royce", "Silver Dawn", "silver-dawn"),
    ("rolls-royce", "Silver Cloud III", "silver-cloud"),
    ("mclaren", "Solus GT", "solus-gt"),
    ("mclaren", "GT", "gt"),
    ("rolls-royce", "La Rose Noire Droptail", "droptail"),
    ("rolls-royce", "Cullinan Black Badge", "cullinan"),
    # iX1, iX3 and XJ220 are models of their own, not iX and XJ
    ("bmw", "iX1 xDrive30", "ix1"),
    ("bmw", "iX3", "ix3"),
    ("bmw", "iX xDrive50", "ix"),
    ("jaguar", "XJ220", "xj220"),
    ("bmw", "M340i", ""),
    ("bmw", "X5 xDrive40i", "x5"),
    ("porsche", "911 GT3 RS", "911"),
    ("porsche", "9120 Carrera", ""),
    ("mercedes-benz", "S 580", "s-class"),
    ("mercedes-benz", "G 63 AMG", "g-class"),
])
def test_spellings_old_models_and_trims(fallback_catalog, brand, title, expected):
    assert fallback_catalog.model_slug(brand, title) == expected


def test_name_starting_like_another_model_is_not_taken_from_its_last_word(tmp_path):
    """Without Silver Dawn in the catalog its name must not turn into Dawn."""
    catalog = Catalog(tmp_path / "catalog.json", ["rolls-royce", "mclaren"])
    catalog.learn("rolls-royce", "Rolls-Royce", [(s, s.title()) for s in (
        "dawn", "wraith", "ghost", "phantom", "silver-spur", "silver-shadow", "droptail", "other")])
    for title in ("Silver Dawn", "Silver Wraith", "Silver Ghost II", "Rolls-Royce Silver Cloud"):
        assert catalog.model_slug("rolls-royce", title) == "", title
    assert catalog.model_slug("rolls-royce", "La Rose Noire Droptail") == "droptail"
    assert catalog.model_slug("rolls-royce", "Amethyst Droptail") == "droptail"
    assert catalog.model_slug("rolls-royce", "Silver Spur II") == "silver-spur"
    assert catalog.model_slug("rolls-royce", "Silver Ghost Black Badge") == ""


def test_model_of_several_words_is_found_after_a_family_word(tmp_path):
    """Continental Flying Spur is a Flying Spur, although Continental GT starts with the same word."""
    catalog = Catalog(tmp_path / "catalog.json", ["bentley"])
    catalog.learn("bentley", "Bentley", [(s, s.title()) for s in (
        "bentayga", "continental-gt", "continental-gtc", "flying-spur", "mulsanne")])
    assert catalog.model_slug("bentley", "Continental Flying Spur") == "flying-spur"
    assert catalog.model_slug("bentley", "Continental Flying Spur Speed") == "flying-spur"
    assert catalog.model_slug("bentley", "Continental GT Speed") == "continental-gt"
    assert catalog.model_slug("bentley", "Continental R") == ""


def test_start_mode_matches_only_the_model_the_name_begins_with(tmp_path):
    catalog = Catalog(tmp_path / "catalog.json", ["bmw", "rolls-royce", "ferrari", "lexus", "mercedes-benz", "tesla"])
    catalog.learn("bmw", "BMW", [("ix", "iX"), ("x5-m", "X5 M")])
    catalog.learn("rolls-royce", "Rolls-Royce", [("wraith", "Wraith")])
    catalog.learn("ferrari", "Ferrari", [("roma", "Roma"), ("ferrari-enzo", "Enzo")])
    catalog.learn("lexus", "Lexus", [("rx-series", "RX-Series")])
    catalog.learn("mercedes-benz", "Mercedes-Benz", [("g-class", "G-Class")])
    catalog.learn("tesla", "Tesla", [("tesla-roadster", "Tesla Roadster")])
    assert catalog.model_slug("bmw", "iX1") == "ix" and catalog.model_slug("bmw", "iX1", start=True) == ""
    assert catalog.model_slug("bmw", "X5", start=True) == ""
    assert catalog.model_slug("rolls-royce", "Silver Wraith", start=True) == ""
    assert catalog.model_slug("ferrari", "Roma Spider", start=True) == "roma"
    assert catalog.model_slug("ferrari", "Enzo", start=True) == "ferrari-enzo"
    assert catalog.model_slug("lexus", "RX", start=True) == "rx-series"
    assert catalog.model_slug("mercedes-benz", "G 63 AMG", start=True) == "g-class"
    assert catalog.model_slug("tesla", "Roadster 2.5", start=True) == "tesla-roadster"


def test_aliases_use_fallback_names_only_for_models_in_the_catalog(tmp_path):
    catalog = Catalog(tmp_path / "catalog.json", ["ferrari"])
    catalog.learn("ferrari", "Ferrari", [("355", "355"), ("ferrari-456", "Ferrari 456"), ("gtc4-lusso", "GTC4 Lusso")])
    aliases = catalog.aliases("ferrari")
    assert aliases["f355"] == "355" and aliases["456"] == "ferrari-456" and aliases["gtc4lusso"] == "gtc4-lusso"
    assert "enzo" not in aliases  # it is in the spare list, but not in the catalog
    assert catalog.model_slug("ferrari", "Ferrari 456 GT") == "ferrari-456"
