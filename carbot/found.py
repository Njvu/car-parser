"""data/found.csv: every new car that matches the filters gets a row. The file opens in Excel."""
import csv
import io
import logging
from datetime import datetime
from pathlib import Path

from carbot.parser import Car
from carbot.sites import site_of

log = logging.getLogger(__name__)

COLUMNS = ("found_at", "site", "brand", "model", "title", "year", "km", "price", "currency", "price_aed", "location",
           "url", "event")


def _text(value: str) -> str:
    """One line of text. A leading apostrophe keeps Excel from running text of a listing as a formula. Semicolons go
    away, because in some countries Excel splits a line at them and the second half could start with a formula."""
    text = " ".join(str(value or "").replace(";", ",").split())
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def _csv(rows: list[tuple], header: bool) -> bytes:
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    if header:
        writer.writerow(COLUMNS)
    writer.writerows(rows)
    return (b"\xef\xbb\xbf" if header else b"") + text.getvalue().encode("utf-8", "replace")


class FoundCsv:
    """Excel locks a file that is open in it. Until found.csv can be written again, new rows are kept in
    found-waiting.csv, so they are not lost even if the program is closed."""

    def __init__(self, path: Path):
        self.path, self.spare = path, path.with_name(f"{path.stem}-waiting.csv")
        self.waiting = self._left()  # rows that are not in found.csv yet
        self.kept = len(self.waiting)  # how many of them are in found-waiting.csv
        self.warned = False

    def _left(self) -> list[tuple]:
        """Rows that the last run could not add to found.csv."""
        if not self.spare.exists():
            return []
        try:
            with self.spare.open(encoding="utf-8-sig", newline="") as file:
                return [tuple(row) for row in csv.reader(file) if len(row) == len(COLUMNS) and tuple(row) != COLUMNS]
        except (OSError, ValueError, csv.Error) as e:
            log.warning("cannot read %s: %s", self.spare, e)
            return []

    def add(self, car: Car, event: str) -> None:
        """event is new or price_drop."""
        self.waiting.append((datetime.now().strftime("%Y-%m-%d %H:%M:%S"), site_of(car.site).name, _text(car.make),
                             _text(car.model), _text(car.title), car.year, car.km, car.price, car.currency, car.aed,
                             _text(car.location), car.url.replace(";", "%3B"), event))
        self.flush()

    def flush(self) -> bool:
        """Adds the waiting rows to found.csv. False if it is locked, then they wait for the next call."""
        if self.waiting:
            try:
                self._append()
            except OSError as e:
                if not self.warned:
                    log.warning("cannot write to %s (%s). If it is open in Excel, close it: new rows are kept in %s and "
                                "will be added later", self.path, e.strerror or e, self.spare.name)
                    self.warned = True
                self._keep()
                return False
            self.waiting, self.warned = [], False
        if self.kept:
            try:
                self.spare.unlink(missing_ok=True)
                self.kept = 0
            except OSError:  # open in Excel too, the next call will try again
                pass
        return True

    def close(self) -> None:
        """The program stops."""
        if not self.flush():
            log.warning("%s is still locked, %d rows stay in %s until the next start", self.path.name,
                        len(self.waiting), self.spare)

    def _append(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fresh = not self.path.exists() or not self.path.stat().st_size
        data = _csv(self.waiting, header=fresh)
        with self.path.open("ab") as file:
            file.write(data)

    def _keep(self) -> None:
        if self.kept == len(self.waiting):
            return
        try:
            self.spare.write_bytes(_csv(self.waiting, header=True))
            self.kept = len(self.waiting)
        except OSError as e:
            log.error("%d rows are not saved yet: %s", len(self.waiting) - self.kept, e)
