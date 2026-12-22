"""List of sites and model names as different sites write them."""
import pytest

from carbot.catalog import Catalog
from carbot.sites import SITES, parse_sites


@pytest.mark.parametrize("value", [None, "", "all"])
def test_parse_sites_defaults_to_all_in_order(value):
    assert parse_sites(value) == list(SITES)


def test_parse_sites_preserves_order_deduplicates_and_rejects_unknown():
    assert parse_sites("encar, dubizzle") == ["encar", "dubizzle"]
    assert parse_sites("encar, dubizzle, encar, dubizzle") == ["encar", "dubizzle"]
    with pytest.raises(ValueError):
        parse_sites("encar, unknown")


@pytest.fixture
def model_catalog(tmp_path):
    models = {
        "mercedes-benz": ["g-class", "s-class", "gle-class", "gle-coupe", "cla", "cla-class", "amg",
                          "eqs", "c-class", "sprinter"],
        "porsche": ["911", "718", "cayenne", "macan"],
        "ferrari": ["sf90-stradale", "f8-tributo", "12cilindri", "roma"],
    }
    catalog = Catalog(tmp_path / "catalog.json", list(models))
    for brand, slugs in models.items():
        catalog.learn(brand, brand, [(slug, slug) for slug in slugs])
    return catalog


@pytest.mark.parametrize(("brand", "name", "expected"), [
    ("mercedes-benz", "G 63 AMG", "g-class"),
    ("mercedes-benz", "Mercedes-AMG G 63", "g-class"),
    ("mercedes-benz", "S 580 4MATIC", "s-class"),
    ("mercedes-benz", "GLE 53 AMG Coupé", "gle-coupe"),
    ("mercedes-benz", "GLE 450", "gle-class"),
    ("mercedes-benz", "AMG GT 63", "amg"),
    ("mercedes-benz", "CLA 45", "cla-class"),
    ("mercedes-benz", "Maybach S 680", "s-class"),
    ("mercedes-benz", "EQS 580", "eqs"),
    ("mercedes-benz", "C200", "c-class"),
    ("mercedes-benz", "Sprinter", "sprinter"),
    ("porsche", "911 Turbo S", "911"),
    ("porsche", "Cayenne Coupé", "cayenne"),
    ("porsche", "718 Cayman GT4", "718"),
    ("ferrari", "SF90 Stradale", "sf90-stradale"),
    ("ferrari", "Ferrari 12Cilindri", "12cilindri"),
    ("ferrari", "Unknown thing", ""),
    ("unknown", "911 Turbo S", ""),
])
def test_model_slug_matches_foreign_names(model_catalog, brand, name, expected):
    assert model_catalog.model_slug(brand, name) == expected


def test_document_lists_only_enabled_sites_in_registry_order(tmp_path):
    catalog = Catalog(tmp_path / "catalog.json", ["ferrari"], sites=["autotrader", "encar", "dubizzle"])
    assert [site["key"] for site in catalog.document()["sites"]] == ["dubizzle", "encar", "autotrader"]
