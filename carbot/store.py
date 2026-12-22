"""SQLite database: listings and lots already seen, settings, exchange rates, messages waiting for Telegram."""
import json
import sqlite3
import time
from dataclasses import MISSING, asdict, fields
from pathlib import Path

from carbot.auctions import ENDED_GRACE, GONE_AFTER, LIVE_WINDOW, MAX_AGE, Lot, sale_time
from carbot.parser import Car
from carbot.sites import DUBIZZLE

# Every field of a lot with its default value, for lots saved before a new field was added
LOT_BLANK = {f.name: ("" if f.default is MISSING else f.default) for f in fields(Lot)}
# An active lot, see the rule in carbot/auctions.py. Parameters come from active_args.
LOT_ACTIVE = "(sale_at > ? OR (sale_at = 0 AND last_seen >= ?)) AND first_seen >= ?"
MESSAGE_KEEP = 3 * 24 * 3600  # older messages are not worth sending, found.csv has the cars anyway


def active_args(now: float) -> tuple[float, float, float]:
    return now - LIVE_WINDOW, now - GONE_AFTER, now - MAX_AGE


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS cars (
            id INTEGER PRIMARY KEY, brand TEXT NOT NULL, title TEXT, url TEXT,
            price INTEGER, first_seen REAL NOT NULL, last_seen REAL NOT NULL)""")
        # Brands whose first pass is done, and when each of them was last checked
        self.db.execute("CREATE TABLE IF NOT EXISTS brands (brand TEXT PRIMARY KEY, seeded_at REAL NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS polled (key TEXT PRIMARY KEY, at REAL NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        # Listings of the other sites: their ids may coincide, so the key is the site and the id
        self.db.execute("""CREATE TABLE IF NOT EXISTS offers (
            site TEXT NOT NULL, id TEXT NOT NULL, brand TEXT NOT NULL, title TEXT, url TEXT, price INTEGER,
            first_seen REAL NOT NULL, last_seen REAL NOT NULL, PRIMARY KEY (site, id))""")
        # Auction lots: data is Lot.wire() as JSON, sale_at is unix time or 0 if unknown
        self.db.execute("""CREATE TABLE IF NOT EXISTS auctions (
            source TEXT NOT NULL, lot_id TEXT NOT NULL, brand TEXT NOT NULL, data TEXT NOT NULL,
            sale_at INTEGER NOT NULL DEFAULT 0, first_seen REAL NOT NULL, last_seen REAL NOT NULL,
            PRIMARY KEY (source, lot_id))""")
        self.db.execute("CREATE INDEX IF NOT EXISTS auctions_brand ON auctions (brand)")
        self.db.execute("""CREATE TABLE IF NOT EXISTS outbox (
            id INTEGER PRIMARY KEY, car TEXT NOT NULL, text TEXT NOT NULL, at REAL NOT NULL)""")
        self.db.commit()

    # ---------- auctions ----------

    def keep_lots(self, lots: list[Lot], now: float | None = None) -> int:
        """Saves new lots and updates known ones. Returns how many are new."""
        now = time.time() if now is None else now
        fresh = 0
        for lot in lots:
            key = (lot.source, str(lot.lot_id))
            known = self.db.execute("SELECT 1 FROM auctions WHERE source = ? AND lot_id = ?", key).fetchone()
            fresh += known is None
            self.db.execute("""INSERT INTO auctions (source, lot_id, brand, data, sale_at, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source, lot_id) DO UPDATE SET brand = excluded.brand, data = excluded.data,
                    sale_at = excluded.sale_at, last_seen = excluded.last_seen""",
                            (*key, lot.brand_slug, json.dumps(lot.wire(), ensure_ascii=False),
                             sale_time(lot.sale_at), now, now))
        self.db.commit()
        return fresh

    @staticmethod
    def _lot_where(brands: list[str], sources: list[str] | None, now: float) -> tuple[str, tuple]:
        """WHERE for active lots of these brands (and auctions, if given) with its parameters."""
        where = f"brand IN ({','.join('?' * len(brands))}) AND {LOT_ACTIVE}"
        args = (*brands, *active_args(now))
        if sources is not None:
            where += f" AND source IN ({','.join('?' * len(sources))})"
            args += tuple(sources)
        return where, args

    def active_lots(self, brands, now: float | None = None, limit: int | None = None, sources=None,
                    keep=None) -> list[dict]:
        """Active lots of these brands as Lot.wire(), the nearest sale first, lots without a date at the end.
        sources narrows it to some auctions (an empty list gives nothing), keep(lot) is a filter of your own,
        limit counts the lots that passed it."""
        brands = list(dict.fromkeys(brands))
        sources = None if sources is None else list(dict.fromkeys(sources))
        if not brands or sources == [] or (limit is not None and limit <= 0):
            return []
        now = time.time() if now is None else now
        where, args = self._lot_where(brands, sources, now)
        rows = self.db.execute(
            f"""SELECT source, lot_id, brand, data, sale_at FROM auctions WHERE {where}
                ORDER BY sale_at = 0, sale_at, first_seen DESC, source, lot_id LIMIT ?""",
            (*args, -1 if limit is None or keep is not None else limit))
        out = []
        for source, lot_id, brand, data, sale_at in rows:
            try:
                saved = json.loads(data)
            except ValueError:
                saved = None
            item = {**LOT_BLANK, **(saved if isinstance(saved, dict) else {})}
            item.update(source=source, lot_id=lot_id, brand_slug=brand, sale_at=sale_at)
            if keep is not None and not keep(item):
                continue
            out.append(item)
            if limit is not None and len(out) >= limit:
                break
        return out

    def count_lots(self, brands, now: float | None = None, sources=None, keep=None) -> int:
        """Number of active lots, same rules as in active_lots."""
        brands = list(dict.fromkeys(brands))
        sources = None if sources is None else list(dict.fromkeys(sources))
        if not brands or sources == []:
            return 0
        if keep is not None:
            return len(self.active_lots(brands, now, sources=sources, keep=keep))
        now = time.time() if now is None else now
        where, args = self._lot_where(brands, sources, now)
        return self.db.execute(f"SELECT COUNT(*) FROM auctions WHERE {where}", args).fetchone()[0]

    def cleanup_lots(self, now: float | None = None) -> int:
        """Deletes lots whose sale is over, lots removed by the site and very old ones."""
        now = time.time() if now is None else now
        cur = self.db.execute("""DELETE FROM auctions WHERE first_seen < ? OR (sale_at > 0 AND sale_at < ?)
                                 OR (sale_at = 0 AND last_seen < ?)""",
                              (now - MAX_AGE, now - LIVE_WINDOW - ENDED_GRACE, now - GONE_AFTER))
        self.db.commit()
        return cur.rowcount

    # ---------- messages waiting for Telegram ----------

    def put_message(self, car: Car, text: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self.db.execute("INSERT INTO outbox (car, text, at) VALUES (?, ?, ?)", (json.dumps(asdict(car)), text, now))
        self.db.commit()

    def next_message(self, now: float | None = None) -> tuple[int, Car, str] | None:
        """The oldest message: its number, the car and the text."""
        now = time.time() if now is None else now
        self.db.execute("DELETE FROM outbox WHERE at < ?", (now - MESSAGE_KEEP,))
        self.db.commit()
        for number, car, text in self.db.execute("SELECT id, car, text FROM outbox ORDER BY id").fetchall():
            try:
                return number, Car(**json.loads(car)), text
            except (ValueError, TypeError):  # saved by another version of the program
                self.drop_message(number)
        return None

    def drop_message(self, number: int) -> None:
        self.db.execute("DELETE FROM outbox WHERE id = ?", (number,))
        self.db.commit()

    # ---------- small values: settings, rates, counters ----------

    def get_meta(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT INTO meta (key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
        self.db.commit()

    # ---------- listings ----------

    def polled_at(self, key: str) -> float | None:
        row = self.db.execute("SELECT at FROM polled WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def touch(self, keys: list[str], now: float | None = None) -> None:
        now = time.time() if now is None else now
        self.db.executemany("INSERT INTO polled (key, at) VALUES (?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET at = excluded.at", [(k, now) for k in keys])
        self.db.commit()

    def has_brand(self, brand: str) -> bool:
        return self.db.execute("SELECT 1 FROM brands WHERE brand = ?", (brand,)).fetchone() is not None

    def mark_brand(self, brand: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO brands (brand, seeded_at) VALUES (?, ?)", (brand, time.time()))
        self.db.commit()

    def price(self, car_id: int | str, site: str = DUBIZZLE) -> tuple[bool, int | None]:
        """Whether the listing was seen before and its last price in the currency of the site."""
        if site == DUBIZZLE:
            row = self.db.execute("SELECT price FROM cars WHERE id = ?", (car_id,)).fetchone()
        else:
            row = self.db.execute("SELECT price FROM offers WHERE site = ? AND id = ?", (site, str(car_id))).fetchone()
        return (row is not None, row[0] if row else None)

    def remember(self, brand: str, car: Car, now: float | None = None) -> None:
        now = time.time() if now is None else now
        if car.site != DUBIZZLE:
            self.db.execute("""INSERT INTO offers (site, id, brand, title, url, price, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(site, id) DO UPDATE SET price = excluded.price, title = excluded.title,
                    url = excluded.url, last_seen = excluded.last_seen""",
                            (car.site, str(car.id), brand, car.title, car.url, car.price, now, now))
            self.db.commit()
            return
        self.db.execute("""INSERT INTO cars (id, brand, title, url, price, first_seen, last_seen)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET price = excluded.price, title = excluded.title,
                url = excluded.url, last_seen = excluded.last_seen""",
                        (car.id, brand, car.title, car.url, car.price, now, now))
        self.db.commit()

    def close(self) -> None:
        self.db.close()
