from dataclasses import replace

import pytest

from carbot.main import DROP, NEW, Settings, decide, wanted
from carbot.prefs import parse_prefs

NOW = 1_700_000_000


@pytest.fixture
def settings():
    return Settings(max_age_hours=24)


def test_first_pass_only_remembers(car, settings):
    assert decide(car, False, None, True, settings, now=NOW) is None
    old = replace(car, created_at=NOW - 25 * 3600, added=NOW)
    assert decide(old, False, None, True, replace(settings, send_existing=True), now=NOW) == (NEW, None)


def test_only_fresh_listings_are_new(car, settings):
    fresh = replace(car, created_at=NOW - 24 * 3600)
    assert decide(fresh, False, None, False, settings, now=NOW) == (NEW, None)
    reposted = replace(car, created_at=NOW - 24 * 3600 - 1, added=NOW)
    assert decide(reposted, False, None, False, settings, now=NOW) is None
    assert decide(replace(car, created_at=0), False, None, False, settings, now=NOW) is None


def test_price_changes(car, settings):
    assert decide(car, True, 1_100_000, False, settings, now=NOW) == (DROP, 1_100_000)
    assert decide(car, True, 900_000, False, settings, now=NOW) is None
    assert decide(car, True, None, False, settings, now=NOW) is None


def test_pause_and_price_drops_are_set_in_the_app(catalog, car):
    ferrari = replace(car, brand_slug="ferrari", model_slug="roma")

    def want(event, **prefs):
        return wanted(parse_prefs({"b": {"ferrari": "*"}, **prefs}, catalog), ferrari, "ferrari", event)

    assert want(NEW) and want(DROP)
    assert want(NEW, drops=False) and not want(DROP, drops=False)
    assert not want(NEW, paused=True) and not want(DROP, paused=True)
    assert not want(NEW, b={"bugatti": "*"})
