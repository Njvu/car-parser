# Car Parser

English | [Русский](README.ru.md)

Car Parser checks five car sites for new listings and two US auctions for lots. You choose brands, models, price, year and mileage in a web app that runs on your own computer. New cars that fit are written to a CSV file and, if you set it up, sent to Telegram. Auction lots are shown in the app.

There is no account and no login. The app opens only on the computer where the program runs.

| Site | Country | Checked (roughly) | Notes |
|---|---|---|---|
| dubizzle | UAE | every 20 seconds | read through a Chromium window |
| Encar | South Korea | every 25 seconds | |
| Carsensor | Japan | every 2.5 minutes | the site shows only the day of posting, not the time |
| AutoTrader.ca | Canada | every 20 seconds | |
| mobile.de | Germany | every 10 minutes | needs your own Bright Data key |
| Copart | USA | every 15 minutes | auction, up to 100 lots per brand, the nearest sales first |
| IAAI | USA | every 30 minutes | auction, up to 100 lots per brand, the nearest sales first |

## Quick start

You need Python 3.11 or newer.

### Windows

1. Install Python from [python.org](https://www.python.org/downloads/). The main button gives you the Python install manager: run it, then open a terminal (press Win, type `cmd`, press Enter) and type `py install default`. If you take the standalone installer instead, tick "Add python.exe to PATH" in it.
2. Download this repository (Code, then Download ZIP) and unpack it.
3. Run `install.bat`. It installs the Python packages into a `.venv` folder next to the program, downloads Chromium and creates a `.env` file for your settings.
4. Run `run.bat`.

### macOS and Linux

```sh
git clone https://github.com/Njvu/car-parser.git
cd car-parser
./install.sh
./run.sh
```

If the shell answers "Permission denied", use `sh install.sh` and `sh run.sh`.

If Chromium does not start on Linux, it probably lacks system libraries:

```sh
sudo .venv/bin/python -m playwright install-deps chromium
```

## What happens after the start

The app opens in your browser at http://127.0.0.1:8080. It has two tabs:

- **Listings**: brands and models, countries, filters, notifications. This is where you say what to look for. Press Save after changes.
- **Auctions**: a table of lots from Copart and IAAI. They have a filter of their own, with a separate list of brands. What you change in Listings does not change it. Press Apply after changes.

Currency and language (English or Russian) are at the top right, they are saved as soon as you choose them. Prices are stored in dirhams, so another currency changes only how they are shown.

A second window is Chromium with dubizzle. Minimize it, but do not close it: the program will open it again, but dubizzle will not be checked for about half an hour. If you don't need the UAE, switch it off in the app and the window will close by itself.

At first dubizzle and both auctions are on, with six brands: Ferrari, Rolls-Royce, Bugatti, Koenigsegg, Porsche and Mercedes-Benz. The app knows 29 brands. Tick the ones you need and switch on other countries. The link next to a brand ("all models") opens the list of its models, there you can choose some of them and set years for each.

**Do not expect cars right away.** The first pass over a brand only remembers what is already on the site. After that it reports new listings and price drops. If you also want the newest of the cars that are already there, put `SEND_EXISTING=1` into `.env` before the first start. On some sites that is more than a hundred cars per brand.

To stop the program, press Ctrl+C in its window. If Windows asks "Terminate batch job (Y/N)?", press Y. Closing the window works too. It finds cars only while it is running.

## Where the results are

New cars go to `data/found.csv`, one row each. A price drop gets a row of its own. The file appears together with the first car. Columns: `found_at`, `site`, `brand`, `model`, `title`, `year`, `km`, `price`, `currency`, `price_aed`, `location`, `url`, `event`. The last one is `new` or `price_drop`, `price_aed` is the price in UAE dirhams.

The file opens in Excel. If all the text lands in one column, your Excel expects semicolons: open the file with Data, From Text/CSV. While the file is open in Excel the program cannot write to it. New rows then go to `found-waiting.csv` next to it and move to `found.csv` after you close the file, or at the next start.

The app does not show the found listings, only auction lots. Lots are not written to the CSV and not sent to Telegram.

Everything else in the `data` folder is for the program itself: `cars.db` holds your settings and every car it has seen, `browser` is the Chromium profile. To start from scratch, stop the program and delete `cars.db`. This also deletes your settings and the count of mobile.de requests, so the limit of 4,900 starts again from zero.

## Telegram

1. Write to [@BotFather](https://t.me/BotFather), send `/newbot` and follow the questions. At the end it gives you a token like `1234567890:AAE...`.
2. Open the chat with your new bot, press Start and send it any message.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` in the browser, with your token instead of `<TOKEN>`. Find `"chat":{"id":123456789`. This number is your chat id. If you see `"result":[]`, send the bot one more message and reload the page.
4. Put both into `.env` and restart the program:

```
TELEGRAM_BOT_TOKEN=1234567890:AAE...
TELEGRAM_CHAT_ID=123456789
```

On every start the bot sends a short message with your brands and sites, so you will see at once that it works. If nothing comes, the reason is in the program's window.

A message has up to four photos, the price, year, mileage and a link. You also get a note when a site stops answering and when it is back. To send cars to a group or a channel, add the bot there (as an administrator in a channel), write something there and open the same page. The id of a group or a channel starts with a minus, copy it with the minus. A public channel can also be written as `@name`. Several chats are separated by commas.

If Telegram does not open from your network, put an HTTP proxy into `TELEGRAM_PROXY`. SOCKS will not work here.

Keep the token to yourself: whoever has it controls the bot.

## Settings in .env

Brands and filters are in the app. The `.env` file is for everything else. Any text editor will do, and the program reads the file only at the start. All of it is optional and explained in [.env.example](.env.example). On macOS Finder hides this file: press Cmd+Shift+. to see it, or run `open -e .env` in the program's folder.

What you are most likely to change:

- `SITES` and `AUCTIONS`: list only the ones you need, for example `SITES=dubizzle,encar`. `AUCTIONS=off` turns the auctions off.
- `BRANDS`: brands that are on at the first start. You can also add a brand the app does not have, for example `toyota`, written as in the dubizzle address. It works on dubizzle only. If you have already saved settings in the app, tick it in the Listings tab after a restart.
- `CITIES`: cities of the UAE you can choose in the app. With a single city the program searches only there.
- `MAX_AGE_HOURS`: how old a listing may be to count as new, 72 hours by default.
- `HEADLESS=1`: no Chromium window. dubizzle may then ask for a check more often.
- `APP_PORT`: if port 8080 is taken.

## Notes on the sites

**dubizzle** sometimes shows a check instead of listings. The program does not solve it. If you gave several addresses in `PROXY`, it moves on to the next one. Otherwise it waits and tries again: first after about 4 minutes, then with longer pauses, half an hour at most.

**mobile.de** works only through [Bright Data](https://brightdata.com), a commercial proxy service. Put your key into `BRIGHTDATA_API_KEY`, restart and switch Germany on in the app. Every request counts against your Bright Data plan. With one request every 10 minutes it is about 4,460 in 31 days. You can change the pause with `MOBILEDE_EVERY_MIN`. The shortest one is about 9 minutes, which keeps the program under 4,900 requests in 31 days. Nothing is requested while Germany is off or the search is paused. One request may not cover all your brands, so with a long list each of them is checked less often.

**Carsensor** does not show the time of posting, so only cars posted today (Japan time) are reported.

**Copart and IAAI** may show a robot check instead of lots. Whether they do depends on your IP address. The Auctions tab will tell you that the lots did not load, and the exact reason is in the program's window. The program tries again later, within an hour or so. Only lots in the USA are collected. IAAI does not show current bids in its list, so those lots have only the "Buy now" price, if there is one.

**Exchange rates** come from the European Central Bank. Price filters are compared in dirhams, so for sites in other currencies the limits are approximate.

## Command line

Options are typed in a terminal. On Windows open the program's folder, type `cmd` in the address bar, press Enter, then type for example `run.bat --port 9000` (in PowerShell it is `.\run.bat --port 9000`). On macOS and Linux: `./run.sh --port 9000`.

- `--ui`: only the app, no requests to the sites. Handy for a look around: open http://127.0.0.1:8080/?demo=1 and the Auctions tab will show made-up lots. Your settings are shown there too, but nothing you change is saved.
- `--once`: one pass over the sites and auctions, then exit, without the app. The first pass only remembers what is on the site, so use it with `SEND_EXISTING=1` or run it regularly, at least every 6 hours.
- `--dry`: print cars in the window instead of writing them to the CSV and sending them. They still count as seen.
- `--no-browser`: do not open the browser tab.
- `--port N`: another port for the app.

mobile.de is skipped with `--once` and `--dry`, because every request to it counts.

## Adding a site

1. Create `carbot/sources/<key>.py` with a class based on `Source` (it is in `carbot/sources/__init__.py`). Set `key` and `interval` and write `latest(brand)`: it returns a list of `Car`, newest first. If one request covers all brands, override `poll` instead. `carbot/sources/autotrader.py` is a good one to copy from.
2. If the time of posting is only on the page of a listing, read it in `enrich`. If the site does not show it at all, the program uses the moment it first saw the car.
3. Add the class to `MODULES` in `carbot/sources/registry.py`.
4. In `carbot/sites.py` describe the site in `SITES`.
5. If the site has its own codes for brands, keep them in `carbot/brands.py` with the others.
6. A currency other than AED, USD, EUR, CAD, JPY or KRW also has to be added to `carbot/money.py`.

Then restart the program, and the new country will be in the Listings tab.

## Adding an auction

1. Create `carbot/auction_sources/<key>.py` with a class based on `AuctionSource` (it is in `carbot/auctions.py`). Set `key`, `name` and `interval` and write `poll(brands)`: it returns a list of `Lot`. Mileage is in kilometres, the time of the sale is in unix seconds. See `copart.py` in the same folder.
2. Add it to `AUCTION_SOURCES` in `carbot/auctions.py`.
3. One test in `tests/test_auction_sources.py` (`test_registry`) checks the list of auctions, add yours there.

If you have already saved settings in the app, switch the new auction on in the filter of the Auctions tab.

## Known limits

- If the program was off for more than 6 hours, the next pass is a first pass again: cars posted during the break are remembered but not reported. With `SEND_EXISTING=1` they are reported.
- Every car is judged once, when it is first seen. If you widen a filter later, older cars will not come, only new ones and price drops.
- Pause does not collect cars for later. What was found during the pause is not reported afterwards.
- If Telegram does not answer, the messages wait and are sent later, also after a restart. Messages older than three days are dropped, the cars stay in the CSV.
- The app cannot be opened from a phone or another computer, because it has no login. If the program runs on a remote machine, use an SSH tunnel with the same port: `ssh -L 8080:127.0.0.1:8080 user@host`.
- Sites change their pages. When that happens, cars from that site stop coming until someone fixes its parser: `carbot/parser.py` for dubizzle, `carbot/sources` for the other sites, `carbot/auction_sources` for the auctions.

## Tests

On Windows:

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

On macOS and Linux use `.venv/bin/python` instead. The tests run on the samples in `tests/fixtures` and do not open the sites. The app itself (`webapp`, plain HTML, CSS and JavaScript) is checked in Chromium. Without Chromium these tests are skipped.

## Please note

The sites may limit or forbid automated access, and their rules change. Read them yourself before you use the program, and do not make the pauses shorter than they are. The project is not affiliated with any of these sites. Names of car brands belong to their owners.

## License

[MIT](LICENSE)
