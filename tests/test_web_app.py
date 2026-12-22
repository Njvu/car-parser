"""The pages in webapp/: checks of the files and a run in Chromium against the real server with a temporary database."""
import json
import re
import time

import pytest
import pytest_asyncio
from playwright.async_api import Error, async_playwright, expect

from carbot.auctions import Lot, lot_state
from carbot.main import WEBAPP
from carbot.user import User
from carbot.webapi import WebApi, state_counts
from helpers import FakeTelegram, dumps

HTML, JS, CSS = ((WEBAPP / name).read_text(encoding="utf-8") for name in ("index.html", "app.js", "app.css"))
DEMO = json.loads((WEBAPP / "demo.json").read_text(encoding="utf-8"))
TEXTS_BLOCK = re.search(r"const TEXTS = (\{.*?\n\});", JS, re.S)
TEXTS = json.loads(TEXTS_BLOCK.group(1))
CYRILLIC = re.compile(r"[А-Яа-яЁё]")


# ---------- files ----------

def test_both_languages_have_the_same_texts():
    def fields(text):
        return set(re.findall(r"\{(\w+)\}", text))

    assert set(TEXTS) == {"en", "ru"} and list(TEXTS["en"]) == list(TEXTS["ru"])
    for key, en in TEXTS["en"].items():
        ru = TEXTS["ru"][key]
        if isinstance(en, dict):  # forms for different numbers
            assert set(en) == {"one", "other"} and set(ru) == {"one", "few", "many", "other"}, key
            assert all("{n}" in text for text in [*en.values(), *ru.values()]), key
            en, ru = en["other"], ru["other"]
        assert en.strip() and ru.strip() and fields(en) == fields(ru) and not CYRILLIC.search(en), key


def test_texts_are_used_and_none_is_missing():
    code = JS.replace(TEXTS_BLOCK.group(0), "")
    in_page = set(re.findall(r'data-(?:t|label)="(\w+)"', HTML))
    assert in_page <= set(TEXTS["en"]) and set(re.findall(r'\bt\("(\w+)"', code)) <= set(TEXTS["en"])
    assert [key for key in TEXTS["en"] if key not in in_page and f'"{key}"' not in code] == []
    assert not CYRILLIC.search(code)


def test_no_dashes_in_the_texts():
    for file in WEBAPP.iterdir():
        assert not re.search("[\u2013\u2014]", file.read_text(encoding="utf-8")), file.name


def test_nothing_is_loaded_from_other_sites():
    assert "://" not in HTML + CSS and not re.search(r"['\"`]\s*(https?:)?//", JS)
    names = re.findall(r'(?:src|href)="([^"#]+)"', HTML)
    assert {"app.js", "app.css"} <= set(names) and all(name == "./" or (WEBAPP / name).is_file() for name in names)
    assert {lot["url"] for lot in DEMO["items"]} == {"https://www.copart.com/", "https://www.iaai.com/"}


def test_texts_from_the_sites_cannot_become_markup():
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function", JS)


def test_plain_black_page():
    assert re.search(r"\nbody \{[^}]*background: #000;", CSS)
    assert not re.search(r"url\(|gradient|shadow|blur|animation|transition|@keyframes|@import|letter-spacing|"
                         r"text-transform|(?:^|[\s;{])filter:", CSS)
    assert "<img" not in HTML and "<svg" not in HTML
    assert all(int(size) <= 2 for size in re.findall(r"border-radius: (\d+)px", CSS))


def test_demo_lots_look_like_real_ones():
    items = DEMO["items"]
    assert DEMO["count"] == len(items) and {lot["source"] for lot in items} == {"copart", "iaai"}
    for lot in items:
        assert {*lot} - {"sale_in", "sourceName"} == {*Lot.__dataclass_fields__} - {"sale_at"}
        assert lot["photo"] == "" and lot["lot_id"].startswith("demo-") and lot_state(lot["location"])
        assert lot["source"] == "copart" or lot["bid"] is None  # IAAI does not show the bids in its list
    assert DEMO["states"] == state_counts([(lot_state(lot["location"]), lot) for lot in items])


# ---------- the app in Chromium ----------

in_browser = pytest.mark.asyncio(loop_scope="module")


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def chromium():
    async with async_playwright() as playwright:
        try:
            browser = await playwright.chromium.launch()
        except Error as e:
            pytest.skip(f"Chromium does not start: {e.message.splitlines()[0]}")
        yield browser
        await browser.close()


@pytest_asyncio.fixture(loop_scope="module")
async def api(store, catalog):
    now = int(time.time())
    lots = [Lot("copart", str(i), "ferrari", f"{2000 + i % 25} Ferrari Roma", model="Roma", year=2000 + i % 25,
                km=1000 * i, bid=1000 + 10 * i, sale_at=now + 3600 * (i + 1), location="Miami, FL", damage="Front End")
            for i in range(60)]
    lots += [Lot("iaai", "macan", "porsche", "2020 Porsche Macan", model="Macan", year=2020, buy_now=20_000,
                 sale_at=now + 600, location="Dallas, TX", damage="Water/Flood", url="https://example.test/lot"),
             Lot("copart", "odd", "bugatti", "2019 <b>Chiron</b>", year=2019, sale_at=now + 1200, url="javascript:alert(1)",
                 location="Permian Basin/Midland-Odessa, TX", damage="Undercarriage/Mechanical/" + "x" * 90)]
    store.keep_lots(lots, now=now)
    server = WebApi(User(store, catalog), WEBAPP, 0)
    server.user.save(dumps({"lang": "en", "b": {"ferrari": "*", "bugatti": "*", "porsche": "*"}, "pmin": 550_000,
                            "auc": {}}))
    await server.start()
    yield server
    await server.close()


@pytest_asyncio.fixture(loop_scope="module")
async def page(chromium, api):
    context = await chromium.new_context(viewport={"width": 1280, "height": 800}, locale="en-US")
    page = await context.new_page()
    page.set_default_timeout(15000)
    expect.set_options(timeout=15000)
    page.errors, page.asked = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("request", lambda r: page.asked.append(r.url))
    yield page
    await context.close()
    assert page.errors == [] and all(url.startswith(api.url) for url in page.asked)


async def open_page(page, api, address="/"):
    await page.goto(api.url + address)
    await page.wait_for_selector("#search" if "#auctions" not in address else ".lots tbody tr", state="attached")
    await expect(page.locator("#loading")).to_be_hidden()


async def no_sideways_scrolling(page, *widths):
    for width in widths:
        await page.set_viewport_size({"width": width, "height": 700})
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width


async def save(page, form="#search", text="Saved"):
    await page.click(f"{form} button.main")
    await expect(page.locator(f"{form} .status")).to_have_text(text)


@in_browser
async def test_page_shows_the_saved_settings(page, api):
    await open_page(page, api)
    await expect(page.locator("nav")).to_contain_text("Auctions (62)")
    names = await page.locator("#search .brands tr:not(.models) label").all_inner_texts()
    assert [name.strip() for name in names] == ["Ferrari", "Bugatti", "Porsche", "Lamborghini"]
    assert await page.input_value("#search [name=pmin]") == "550,000" and await page.input_value("#cur") == "AED"
    assert await page.is_checked("#sites [value=dubizzle]") and await page.is_visible("#uae")
    await page.uncheck("#sites [value=dubizzle]")
    assert not await page.is_visible("#uae") and not await page.is_visible("#last")
    assert await page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(0, 0, 0)"
    await no_sideways_scrolling(page, 320, 820, 1920)


@in_browser
async def test_focused_field_is_never_under_the_buttons(page, api):
    await page.set_viewport_size({"width": 360, "height": 480})
    for address, form in (("/", "#search"), ("/#auctions", "#filter")):
        await open_page(page, api, address)
        await page.evaluate("document.querySelector('#filter-box').open = true")
        await page.focus(f"{form} .brands > input")
        seen = 0
        while await page.evaluate("!document.activeElement.closest('.bar')"):
            assert await page.evaluate("document.activeElement.getBoundingClientRect().bottom <= "
                                       f"document.querySelector('{form} .bar').getBoundingClientRect().top")
            await page.keyboard.press("Tab")
            seen += 1
        assert seen > 15


@in_browser
async def test_brand_with_models_is_saved_and_the_rest_stays(page, api):
    async def newer(route):  # the program knows a setting that the page does not
        answer = await (await route.fetch()).json()
        answer["prefs"]["future"] = {"a": 1}
        await route.fulfill(json=answer)

    sent = []
    page.on("request", lambda r: r.method == "POST" and sent.append(r.post_data_json))
    await page.route("**/api/me", newer)
    await open_page(page, api)
    before = api.user.prefs()
    await page.fill("#search .brands > input", "por")
    await expect(page.locator("#search .brands tr:not(.models):visible")).to_have_count(1)
    await page.get_by_role("button", name="Porsche: all models").click()
    models = page.locator("#search .models:visible")
    await models.locator("select").select_option("only")
    await page.fill("#search .brands > input", "ferrari")
    await page.click("#search button.main")
    await expect(page.locator("#search .status")).to_have_text("Correct the marked fields first")
    await expect(models.locator("select")).to_be_focused()  # the brand is shown again
    assert sent == []

    await models.get_by_label("911", exact=True).check()
    await models.get_by_label("911, year from").fill("2015")
    await expect(page.get_by_role("button", name="Porsche: 1 model")).to_be_visible()
    await page.fill("#search [name=ymin]", "2020")
    await page.fill("#search [name=ymax]", "2010")
    await expect(page.locator("#search-y")).to_have_text('"From" is greater than "to"')
    await page.fill("#search [name=ymax]", "")
    await save(page)
    prefs = api.user.prefs()
    assert prefs.brands["porsche"] == ("only", frozenset({"911"})) and prefs.years == {"porsche/911": (2015, None)}
    assert (prefs.year_min, prefs.year_max, prefs.price_min) == (2020, None, 550_000)
    assert prefs.auc == before.auc and prefs.auc.brands["porsche"][0] == "*"
    assert len(sent) == 1 and sent[0]["future"] == {"a": 1} and "auc" not in sent[0]


@in_browser
async def test_currency_does_not_change_the_saved_price(page, api):
    await open_page(page, api)
    await page.fill("#search [name=kmax]", "90 000")
    await page.select_option("#cur", "USD")
    await expect(page.locator("#search [name=pmin]")).to_have_value("149,762")
    prefs = api.user.prefs()  # the mileage is still not saved
    assert (prefs.currency, prefs.price_min, prefs.km_max) == ("USD", 550_000, None)
    await expect(page.locator("#search .status")).to_have_text("Unsaved changes")
    await page.fill("#search [name=pmin]", "149763")
    await page.fill("#search [name=pmin]", "149,762")  # the same as it was
    await save(page)
    assert (api.user.prefs().price_min, api.user.prefs().km_max) == (550_000, 90_000)

    await page.select_option("#cur", "KRW")
    await expect(page.get_by_role("group", name="Price, KRW")).to_have_count(1)  # the other form is hidden
    await page.fill("#search [name=pmax]", "1 000 000 000")
    await save(page)
    assert api.user.prefs().price_max == 2_600_000 and api.user.prefs().price_min == 550_000
    assert await page.input_value("#search [name=pmax]") == "1,000,000,000"
    await page.fill("#search [name=pmax]", await page.input_value("#search [name=pmin]"))  # the same price in both
    await save(page)
    assert api.user.prefs().price_max == api.user.prefs().price_min == 550_000


@in_browser
async def test_price_is_checked_again_in_the_new_currency(page, api):
    await open_page(page, api)
    await page.select_option("#cur", "USD")
    await expect(page.locator("#search [name=pmin]")).to_have_value("149,762")
    await page.fill("#search [name=pmax]", "5000000000")
    await save(page, text="Correct the marked fields first")
    await expect(page.locator("#search-p")).to_have_text("The number is too large")
    await page.select_option("#cur", "KRW")
    await expect(page.locator("#search-p")).to_have_text("")
    await expect(page.locator("#search .status")).to_have_text("Unsaved changes")
    await save(page)
    assert api.user.prefs().price_max == 13_000_000


@in_browser
async def test_changes_made_during_a_save_stay_unsaved(page, api):
    held = []
    await open_page(page, api)
    await page.route("**/api/prefs", lambda route: held.append(route))
    field = page.locator("#search [name=kmax]")
    for sent, typed in (("50000", ""), ("70000", "60000")):  # back to what was saved before and a new number
        await field.fill(sent)
        async with page.expect_request("**/api/prefs"):
            await page.click("#search button.main")
        await field.fill(typed)
        await held.pop().continue_()
        await expect(page.locator("#search .status")).to_have_text("Unsaved changes")
        assert api.user.prefs().km_max == int(sent) and (await field.input_value()).replace(",", "") == typed
    await page.unroute("**/api/prefs")
    await save(page)
    assert api.user.prefs().km_max == 60_000


@in_browser
async def test_auction_filter_is_saved_on_its_own(page, api):
    await open_page(page, api, "/#auctions")
    await page.evaluate("location.hash = '#listings'")
    await page.check("#search [data-key=paused]")
    await page.evaluate("location.hash = '#auctions'")
    await page.click("#filter-box > summary")
    await page.uncheck("#filter .brands [value=ferrari]")
    await page.check("#states [value=TX]")
    await page.fill("#filter [name=pmax]", "100000")
    await expect(page.locator("#not-applied")).to_be_visible()
    await save(page, "#filter", "Applied, 2 lots")
    await expect(page.locator(".lots tbody tr")).to_have_count(2)
    prefs = api.user.prefs()
    assert set(prefs.brands) == {"ferrari", "bugatti", "porsche"} and set(prefs.auc.brands) == {"bugatti", "porsche"}
    assert prefs.auc.states == {"TX"} and prefs.auc.price_max == 100_000 and prefs.price_max is None
    assert not prefs.paused

    await page.evaluate("location.hash = '#listings'")
    await expect(page.locator("#search .status")).to_have_text("Unsaved changes")
    await save(page)
    assert api.user.prefs().paused and api.user.prefs().auc == prefs.auc

    await page.evaluate("location.hash = '#auctions'")
    await page.click("#filter button[type=reset]")
    assert api.user.prefs().auc == prefs.auc  # only after Apply
    await save(page, "#filter", "Applied, 62 lots")
    auc = api.user.prefs().auc
    assert set(auc.brands) == {"ferrari", "bugatti", "porsche"} and not auc.states and auc.price_max is None


@in_browser
async def test_list_of_lots(page, api):
    await open_page(page, api, "/#auctions")
    rows = page.locator(".lots tbody tr")
    await expect(rows).to_have_count(50)
    await no_sideways_scrolling(page, 320, 820, 1101, 1920)
    await page.set_viewport_size({"width": 1280, "height": 800})
    first = (await rows.nth(0).inner_text()).replace("\xa0", " ")
    assert "Porsche Macan" in first and "IAAI" in first and "not stated" in first and "in 10 min" in first
    assert "AED 73,450" in first and "$20,000" in first
    link = rows.nth(0).get_by_role("link")
    assert await link.get_attribute("rel") == "noopener noreferrer" and await link.get_attribute("target") == "_blank"
    assert "<b>Chiron</b>" in await rows.nth(1).inner_text() and await rows.nth(1).locator("a, b").count() == 0
    await page.click("#more")
    await expect(rows).to_have_count(62)
    await expect(page.locator("#more")).to_be_hidden()

    head = page.locator(".lots thead")
    await head.get_by_role("button", name="Mileage").click()
    assert "0 km" in await rows.nth(0).inner_text()
    await head.get_by_role("button", name="Mileage").click()
    assert "59,000 km" in await rows.nth(0).inner_text() and "not stated" in await rows.nth(61).inner_text()
    await expect(head.locator("[aria-sort=descending]")).to_have_text("Mileage")
    await page.select_option("#sort", "price")
    assert "$1,000" in await rows.nth(0).inner_text() and "Chiron" in await rows.nth(61).inner_text()

    # a quiet refresh does not move the page, even if lots above are gone
    await page.evaluate("scrollTo(0, 2000)")
    seen = "[...document.querySelectorAll('.lots tbody tr')].find((row) => row.getBoundingClientRect().bottom > 0)"
    was = await page.evaluate(f"[{seen}.innerText, {seen}.getBoundingClientRect().top]")
    api.user.store.db.execute("DELETE FROM auctions WHERE lot_id IN ('1', '2', '3')")
    await page.evaluate("loadLots()")
    await expect(rows).to_have_count(59)
    assert await page.evaluate(f"[{seen}.innerText, {seen}.getBoundingClientRect().top]") == was


@in_browser
async def test_list_is_renewed_quietly(page, api):
    await page.clock.install()
    await open_page(page, api, "/#auctions")
    times = lambda: sum(url.endswith("/api/auctions") for url in page.asked)
    assert times() == 1
    await page.clock.run_for(60_000)
    await expect(page.locator(".lots tbody tr").nth(0)).to_contain_text("in 9 min")
    assert times() == 1
    await page.clock.run_for(60_000)
    assert times() == 2
    api.user.save_auctions({"b": {"lamborghini": "*"}})
    await page.clock.run_for(120_000)
    await expect(page.locator("#message")).not_to_have_text("")
    await page.clock.run_for(60_000)
    assert times() == 4  # an empty list is asked for every minute


@in_browser
async def test_language_and_messages(page, api):
    await open_page(page, api)
    await page.fill("#search [name=ymin]", "1900")
    await page.select_option("#lang", "ru")
    await expect(page.locator("nav")).to_contain_text("Аукционы (62)")
    assert await page.get_attribute("html", "lang") == "ru" and api.user.prefs().lang == "ru"
    await expect(page.locator("#search-y")).to_contain_text("Введите год от 1950")
    await page.click("#search button[type=reset]")
    assert await page.locator("#search-y").inner_text() == "" and await page.input_value("#search [name=ymin]") == ""

    api.user.auction_down["iaai"] = time.time() + 600
    api.user.save_auctions({"b": {}})
    await page.click("nav a[href='#auctions']")
    await page.evaluate("loadLots()")
    await expect(page.locator("#failed")).to_contain_text("IAAI не ответил")
    await page.reload()
    await expect(page.locator("#message")).to_contain_text("не выбрана ни одна марка")


@in_browser
async def test_send_latest(page, api):
    api.user.tg, api.user.chats = FakeTelegram(), ["42"]
    await open_page(page, api)
    await page.get_by_role("button", name="Send latest").click()
    await expect(page.locator("#last .note")).to_contain_text("Nothing to show yet")
    await expect(page.locator("#where")).to_contain_text("sent to Telegram")


@in_browser
async def test_program_that_does_not_answer(page, api):
    await page.route("**/api/me", lambda route: route.abort())
    await page.goto(api.url)
    await expect(page.locator("#problem")).to_contain_text("The program does not answer")
    await page.unroute("**/api/me")
    await page.click("#problem button")
    await expect(page.locator("#search")).to_be_visible()
    await expect(page.locator("#problem")).to_be_hidden()

    for answers in ("search.submit(savePrefs)", "filter.submit(saveFilter)", "loadLots()"):  # any of them clears the message
        await page.route("**/api/me", lambda route: route.abort())
        await page.select_option("#cur", "USD")
        await expect(page.locator("#problem")).to_contain_text("The program does not answer")
        await page.unroute("**/api/me")
        await page.evaluate(answers)
        await expect(page.locator("#problem")).to_be_hidden()

    await page.route("**/api/prefs", lambda route: route.fulfill(status=400, json={"message": "from the program"}))
    await page.check("#search [data-key=paused]")
    await save(page, text="from the program")
    asked = []

    async def answer(dialog):
        asked.append(dialog.type)
        await dialog.accept()

    page.on("dialog", answer)
    await page.reload()  # the change was not saved
    assert asked == ["beforeunload"] and not await page.is_checked("#search [data-key=paused]")


@in_browser
async def test_demo_saves_nothing(page, api):
    before = api.user.saved
    await open_page(page, api, "/?demo=1#auctions")
    await expect(page.locator(".lots tbody tr")).to_have_count(len(DEMO["items"]))
    await expect(page.locator("#demo")).to_be_visible()
    await page.select_option("#cur", "USD")
    await expect(page.locator(".lots tbody")).to_contain_text("$61,500")
    await page.click("nav a[href='#listings']")
    await page.check("#search [data-key=paused]")
    await save(page, text="This is a demo, nothing was saved.")
    assert api.user.saved == before and api.user.prefs().currency == "AED"
