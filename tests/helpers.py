"""Stand-ins for the sites and Telegram, shared by the tests."""
import json

from carbot.browser import Blocked

NOW = 1_800_000_000


def hit(car_id, brand="ferrari", model="roma", price=1_000_000, created=NOW - 3600, seller="OW", city="dubai"):
    """One listing as in the data of a dubizzle page."""
    return {
        "id": car_id, "name": {"en": f"{brand} {car_id}"}, "price": price, "seller_type": seller,
        "created_at": created, "added": NOW,
        "absolute_url": {"en": f"https://{city}.dubizzle.com/motors/used-cars/x/{car_id}/"},
        "category": {"en": ["Used Cars", brand.title(), model.title()], "slug": ["used-cars", brand, model]},
        "details": {"Year": {"en": {"value": 2023}, "slug": "year"},
                    "Kilometers": {"en": {"value": 500}, "slug": "kilometers"}},
    }


def page(hits=(), models=(), brand="ferrari"):
    """Data of a dubizzle page: listings and models from its filters."""
    options = [{"value": f"motors/used-cars/{brand}/{slug}", "label": {"en": name}} for slug, name in models]
    return {"props": {"actions": [
        {"type": "listings/fetchListingDataForQuery/fulfilled",
         "payload": {"hits": list(hits), "pagination": {"totalHits": len(hits)}}},
        {"type": "filters/definition/fulfilled", "payload": {"options": options}},
    ]}}


class FakeSite:
    """dubizzle without a browser."""

    def __init__(self):
        self.pages, self.feed = {}, page()
        self.running, self.requests, self.calls = True, 0, []
        self.proxy, self.captcha_on, self.feed_error = None, set(), None
        self.restarts, self.restart_error, self.starts, self.closed = [], None, 0, 0

    async def start(self, fresh=False):
        self.starts += 1
        self.running = True

    async def close(self):
        self.closed += self.running
        self.running = False

    async def restart(self, fresh=False):
        self.restarts.append(fresh)
        if self.restart_error:
            self.running = False
            raise self.restart_error
        self.running, self.requests = True, 0

    async def brand_data(self, brand, page_no=1):
        self.requests += 1
        self.calls.append(brand)
        if not self.running:
            raise Blocked(f"{brand}: the browser is not running")
        if self.proxy in self.captcha_on:
            raise Blocked(f"{brand}: no data", captcha=True)
        if brand not in self.pages:
            raise Blocked(f"{brand}: no listings")
        return self.pages[brand]

    async def feed_data(self):
        self.requests += 1
        if self.feed_error:
            raise self.feed_error
        return self.feed


class FakeTelegram:
    def __init__(self):
        self.sent, self.notices, self.dead, self.rejected = [], [], set(), False

    def describe(self, err):
        return str(err)

    async def me(self):
        return {"username": "test_bot"}

    async def send(self, car, text, chats):
        alive = [c for c in chats if c not in self.dead]
        self.sent += [(c, car.id, text) for c in alive]
        return len(alive)

    async def notice(self, text, chats):
        self.notices.append(text)
        return len(chats)

    async def close(self):
        pass

    @property
    def ids(self):
        return [car_id for _, car_id, _ in self.sent]


def rows(path):
    """Rows of found.csv as dictionaries."""
    import csv
    with open(path, encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False)
