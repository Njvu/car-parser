from dataclasses import replace

from carbot.store import MESSAGE_KEEP, Store


def test_brands_and_prices_survive_a_restart(tmp_path, car):
    path = tmp_path / "data" / "cars.db"
    store = Store(path)
    assert not store.has_brand("ferrari") and store.price(car.id) == (False, None)
    store.mark_brand("ferrari")
    store.mark_brand("ferrari")
    store.remember("ferrari", car, now=100)
    assert store.price(car.id) == (True, 1000000)
    store.remember("ferrari", replace(car, price=900000), now=200)
    assert store.price(car.id) == (True, 900000)
    store.remember("ferrari", replace(car, price=None), now=300)
    store.close()

    store = Store(path)
    assert store.has_brand("ferrari") and not store.has_brand("bugatti")
    assert store.price(car.id) == (True, None)
    store.close()


def test_small_values_are_overwritten(store):
    assert store.get_meta("rates") is None
    store.set_meta("rates", "1")
    store.set_meta("rates", "2")
    assert store.get_meta("rates") == "2"


def test_messages_wait_in_order_and_old_ones_are_dropped(store, car):
    korean = replace(car, id="kr-1", site="encar", photos=["https://photo.test/1.jpg"])
    store.put_message(car, "first", now=100)
    store.db.execute("INSERT INTO outbox (car, text, at) VALUES ('{\"unknown\": 1}', 'broken', 150)")
    store.put_message(korean, "second", now=200)
    number, first, text = store.next_message(now=300)
    assert (first, text) == (car, "first") and store.next_message(now=300)[0] == number
    store.drop_message(number)
    assert store.next_message(now=300)[1:] == (korean, "second")
    assert store.next_message(now=201 + MESSAGE_KEEP) is None


def test_ids_of_different_sites_do_not_mix(store, car):
    korean = replace(car, site="encar", currency="KRW", price=50_000_000)
    store.remember("ferrari", replace(car, price=100_000))
    assert store.price(123, "encar") == (False, None)
    store.remember("ferrari", korean)
    store.remember("ferrari", replace(korean, id="ABC-123", price=60_000_000))
    assert store.price(123) == (True, 100_000)
    assert store.price("123", "encar") == store.price(123, "encar") == (True, 50_000_000)
    assert store.price("ABC-123", "encar") == (True, 60_000_000) and store.price("ABC-123", "carsensor")[0] is False


def test_database_has_no_tables_for_users(store):
    tables = {name for name, in store.db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tables == {"cars", "offers", "brands", "polled", "meta", "auctions", "outbox"}
