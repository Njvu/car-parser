import csv
from dataclasses import replace

import pytest

from carbot.found import COLUMNS, FoundCsv
from helpers import rows


def test_file_opens_in_excel_and_grows(tmp_path, car):
    path = tmp_path / "data" / "found.csv"
    FoundCsv(path).add(car, "new")
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbffound_at,site,brand") and raw.count(b"\r\n") == 2

    korean = replace(car, id="k1", site="encar", currency="KRW", price=50_000_000, price_aed=130_000,
                     title='Феррари "Roma", 2024', km=None, location="Seoul")
    FoundCsv(path).add(korean, "price_drop")  # another start of the program
    assert path.read_bytes().count(b"\xef\xbb\xbf") == 1
    first, second = rows(path)
    assert tuple(first) == COLUMNS
    assert first["found_at"][:2] == "20" and len(first["found_at"]) == 19
    assert {k: v for k, v in first.items() if k != "found_at"} == {
        "site": "Dubizzle", "brand": "Ferrari", "model": "SF90 Stradale", "title": "Ferrari SF90", "year": "2023",
        "km": "10200", "price": "1000000", "currency": "AED", "price_aed": "1000000",
        "location": "Dubai, Al Quoz, Area", "url": "https://example.test/car/123", "event": "new"}
    assert (second["site"], second["title"], second["km"], second["event"]) == (
        "Encar", 'Феррари "Roma", 2024', "", "price_drop")
    assert (second["price"], second["currency"], second["price_aed"]) == ("50000000", "KRW", "130000")


def test_text_of_a_listing_is_never_a_formula(tmp_path, car):
    path = tmp_path / "found.csv"
    FoundCsv(path).add(replace(car, title='=HYPERLINK("http://bad.test")', model="+1", location=" @x\n y"), "new")
    FoundCsv(path).add(replace(car, title="BMW X5; =cmd|'/c calc'!A1; full option", url="https://a.test/1;=1+1"), "new")
    first, second = rows(path)
    assert first["title"].startswith("'=") and first["model"] == "'+1" and first["location"] == "'@x y"
    assert second["title"] == "BMW X5, =cmd|'/c calc'!A1, full option" and second["url"] == "https://a.test/1%3B=1+1"
    with open(path, encoding="utf-8-sig", newline="") as file:  # in some countries Excel splits at semicolons
        cells = [cell.strip() for row in csv.reader(file, delimiter=";") for cell in row]
    assert not any(cell.startswith(("=", "+", "-", "@")) for cell in cells)


def test_rows_wait_while_the_file_is_locked(tmp_path, car, monkeypatch, caplog):
    def locked(self):
        raise PermissionError(13, "Permission denied")

    found, spare = FoundCsv(tmp_path / "found.csv"), tmp_path / "found-waiting.csv"
    with monkeypatch.context() as patch:
        patch.setattr(FoundCsv, "_append", locked)
        found.add(car, "new")
        for _ in range(3):
            assert not found.flush()
        assert not found.path.exists() and caplog.text.count("Excel") == 1  # said once, not every half a minute
        found.add(replace(car, title="Second"), "new")
        assert [row["title"] for row in rows(spare)] == ["Ferrari SF90", "Second"]
    assert found.flush() and len(rows(found.path)) == 2 and not found.waiting and not spare.exists()

    with monkeypatch.context() as patch:
        patch.setattr(FoundCsv, "_append", locked)
        found.add(replace(car, title="Third"), "new")
        assert caplog.text.count("Excel") == 2 and len(rows(spare)) == 1
    again = FoundCsv(found.path)  # the window was closed, the next start adds the rows
    again.add(replace(car, title="Fourth", km=None), "price_drop")
    assert [row["title"] for row in rows(found.path)][2:] == ["Third", "Fourth"] and not spare.exists()
    assert rows(found.path)[2]["price"] == "1000000" and rows(found.path)[3]["km"] == ""


def test_both_files_are_locked(tmp_path, car, monkeypatch, caplog):
    found = FoundCsv(tmp_path / "found.csv")
    found.path.mkdir()  # cannot be opened for writing
    found.spare.mkdir()
    found.add(car, "new")
    found.close()
    assert len(found.waiting) == 1 and "1 rows are not saved yet" in caplog.text
    found.path.rmdir()
    assert found.flush() and len(rows(found.path)) == 1


@pytest.mark.parametrize("empty", [True, False])
def test_header_is_written_once(tmp_path, car, empty):
    path = tmp_path / "found.csv"
    if empty:
        path.touch()
    found = FoundCsv(path)
    for n in range(3):
        found.add(replace(car, id=n), "new")
    assert len(rows(path)) == 3 and path.read_text(encoding="utf-8-sig").count("found_at") == 1
