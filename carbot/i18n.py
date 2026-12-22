"""Texts in Russian and English. The language is chosen in the app (prefs.lang).

t(lang, key, **kw) returns the text, an unknown language falls back to Russian. Brands and models are not translated."""
import ctypes
import locale
import os
import sys

LANGS = ("ru", "en")
DEFAULT_LANG = "ru"
# Browser languages that start with a Russian interface, all others start with English
RU_CODES = {"ru", "uk", "be", "kk"}


def lang_of(code) -> str:
    """Language code of the browser ("ru", "en-US", "uk") -> language of the app. No code means Russian."""
    if not isinstance(code, str) or not code.strip():
        return DEFAULT_LANG
    base = code.strip().lower().replace("_", "-").split("-")[0]
    return "ru" if base in RU_CODES else "en"


def system_lang() -> str:
    """Language of this computer, used until a browser opens the app."""
    if sys.platform == "win32":
        code = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage())
    else:
        code = next(filter(None, map(os.getenv, ("LC_ALL", "LC_MESSAGES", "LANG"))), None)
    return lang_of(code or "en")


TEXTS: dict[str, tuple[str, str]] = {
    # ---------- a listing ----------
    "mark_new": ("🆕 Новое объявление", "🆕 New listing"),
    "mark_price_drop": ("📉 Цена снижена", "📉 Price drop"),
    "mark_latest": ("📋 Последнее на сайте", "📋 Latest listing"),
    "no_price": ("цена не указана", "price not listed"),
    "km": ("{km} км", "{km} km"),
    "posted": ("🕒 размещено {when}", "🕒 Posted {when}"),
    "open_on": ("Открыть на {site}", "Open on {site}"),
    "seller_owner": ("Владелец", "Owner"),
    "seller_dealer": ("Дилер", "Dealer"),
    "seller_private": ("Частник", "Private seller"),

    # ---------- summary of the settings ----------
    "sum_brands": ("Марки: {items}", "Brands: {items}"),
    "sum_nothing": ("ничего не выбрано", "none selected"),
    "sum_all_models": ("{brand} (все модели)", "{brand} (all models)"),
    "sum_some_models": ("{brand} ({count} из {total})", "{brand} ({count} of {total})"),
    "sum_years": ("Годы моделей: {items}", "Model years: {items}"),
    "year_from": ("от {year}", "from {year}"),
    "year_to": ("до {year}", "up to {year}"),
    "sum_countries": ("Страны: {items}", "Countries: {items}"),
    "sum_city": ("Город: {city}", "City: {city}"),
    "whole_country": ("вся страна", "all cities"),
    "sum_currency": ("Валюта: {cur}", "Currency: {cur}"),
    "f_price_from": ("цена от {value}", "price from {value}"),
    "f_price_to": ("цена до {value}", "price up to {value}"),
    "f_year_from": ("год от {year}", "year from {year}"),
    "f_year_to": ("год до {year}", "year up to {year}"),
    "f_km_from": ("пробег от {km} км", "mileage from {km} km"),
    "f_km_to": ("пробег до {km} км", "mileage up to {km} km"),
    "f_owners": ("только от владельцев", "owners only"),
    "f_dealers": ("только от дилеров", "dealers only"),
    "f_gcc": ("только GCC", "GCC specs only"),
    "f_gcc_uae": (" (для ОАЭ)", " (UAE)"),
    "sum_filters": ("Фильтры: {items}", "Filters: {items}"),
    "sum_none": ("нет", "none"),
    "sum_auctions": ("Аукционы: {items}", "Auctions: {items}"),
    "sum_auc_same": ("марки как в объявлениях", "same brands as in listings"),
    "sum_auc_only": ("только {names}", "{names} only"),
    "sum_auc_no_sources": ("аукционы не выбраны", "no auctions selected"),
    "sum_auc_states": ("штаты: {codes}", "states: {codes}"),
    "sum_auc_dmg_noserious": ("без серьёзных повреждений", "no serious damage"),
    "sum_auc_dmg_light": ("только лёгкие повреждения", "light damage only"),
    "sum_auc_dmg_none": ("без повреждений", "no damage"),
    "sum_auc_bn": ("только «купить сразу»", "Buy now only"),
    "sum_auc_when_24h": ("торги в ближайшие 24 ч", "sale within 24 h"),
    "sum_auc_when_3d": ("торги в ближайшие 3 дня", "sale within 3 days"),
    "sum_auc_when_7d": ("торги в ближайшие 7 дней", "sale within 7 days"),
    "sum_drops": ("Снижение цены: {state}", "Price drop alerts: {state}"),
    "drops_on": ("сообщать", "on"),
    "drops_off": ("не сообщать", "off"),
    "sum_paused": ("⏸ Пауза: объявления не приходят", "⏸ Paused: no listings are sent"),

    # ---------- errors in the settings ----------
    "err_flag": ("{key}: нужно true или false", "{key}: must be true or false"),
    "err_number": ("{key}: нужно целое число от {low} до {high}", "{key}: must be a whole number from {low} to {high}"),
    "err_choice": ("{key}: допустимо только {allowed}", "{key}: allowed values are {allowed}"),
    "err_city": ("city: нужно название города или any", "city: must be a city name or any"),
    "err_sites": ("sites: нужен список площадок", "sites: must be a list of sites"),
    "err_rule": ("b: у марки должно быть \"*\", only или except", "b: a brand must be \"*\", only or except"),
    "err_rule_list": ("b: у марки должно быть \"*\", only или except со списком моделей",
                      "b: a brand must be \"*\", only or except with a list of models"),
    "err_my": ("my: нужен список марок", "my: must be a list of brands"),
    "err_ym": ("ym: нужен объект «марка/модель»: [от, до]", "ym: must be an object \"brand/model\": [from, to]"),
    "err_ym_years": ("ym: у модели нужны годы от {low} до {high} или null",
                     "ym: model years must be from {low} to {high} or null"),
    "err_ym_order": ("годы модели: «от» больше «до»", "model years: \"from\" is greater than \"to\""),
    "err_auc": ("auc: нужен объект с фильтром аукционов", "auc: must be an object with the auction filter"),
    "err_auc_src": ("auc.src: нужен список аукционов", "auc.src: must be a list of auctions"),
    "err_auc_st": ("auc.st: нужен список штатов США, коды из двух букв (CA, TX)",
                   "auc.st: must be a list of US states, two-letter codes (CA, TX)"),
    "err_object": ("настройки должны быть объектом", "settings must be an object"),
    "err_version": ("неизвестная версия настроек, обновите страницу", "unknown settings version, reload the page"),
    "err_brands": ("b: нужен объект с марками", "b: must be an object with brands"),
    "err_price_order": ("цена «от» больше цены «до»", "price \"from\" is greater than \"to\""),
    "err_year_order": ("год «от» больше года «до»", "year \"from\" is greater than \"to\""),
    "err_km_order": ("пробег «от» больше пробега «до»", "mileage \"from\" is greater than \"to\""),
    "err_too_big": ("слишком большой набор настроек", "the settings are too large"),
    "err_garbled": ("настройки пришли в непонятном виде", "the settings arrived in an unreadable form"),
    "err_utf8": ("не UTF-8", "not UTF-8"),

    # ---------- "Send latest" ----------
    "last_too_often": ("Слишком часто. Повторите через полминуты.", "Too many requests. Try again in 30 seconds."),
    "last_not_ready": ("Пока нечего показать: первый проход по сайтам ещё не закончился. Повторите через минуту.",
                       "Nothing to show yet: the first pass over the sites isn't finished. Try again in a minute."),
    "last_nothing": ("По вашим маркам, площадкам и городу сейчас ничего нет.",
                     "There's nothing for your brands, sites and city right now."),
    "last_partly": ("Отправил {sent} из {total}, остальные не прошли. Попробуйте ещё раз.",
                    "Sent {sent} of {total}, the rest didn't go through. Please try again."),
    "last_no_telegram": ("Telegram не настроен. Новые машины записываются в data/found.csv.",
                         "Telegram is not set up. New cars are written to data/found.csv."),

    # ---------- service messages in Telegram ----------
    "started": ("✅ Car Parser запущен\nМарки: {brands}\nСайты: {sites}",
                "✅ Car Parser is running\nBrands: {brands}\nSites: {sites}"),
    "started_area": ("\nГде ищу на dubizzle: {area}", "\nWhere on dubizzle: {area}"),
    "site_back": ("✅ {name} снова работает. Не отвечал {minutes} мин.", "✅ {name} is back after {minutes} min."),
    "site_down": ("⚠️ {name} не отвечает. Программа продолжает пробовать и напишет, когда сайт заработает.",
                  "⚠️ {name} does not answer. The program keeps trying and will write to you when the site is back."),
    "auction_back": ("✅ Аукцион {name} снова работает. Не отвечал {minutes} мин.",
                     "✅ {name} auction is back after {minutes} min."),
    "auction_down": ("⚠️ Аукцион {name} не отвечает. Программа продолжает пробовать и напишет, когда он заработает.",
                     "⚠️ {name} auction does not answer. The program keeps trying and will write to you when it is "
                     "back."),
    "dubizzle_back": ("✅ dubizzle снова работает. Не отвечал {minutes} мин.",
                      "✅ dubizzle is back after {minutes} min."),
    "dubizzle_down": ("⚠️ dubizzle не отвечает. Возможно, сайт просит пройти проверку или окно Chromium закрыто, "
                      "точная причина в окне программы.\n"
                      "Программа попробует снова через несколько минут и напишет, когда сайт ответит.",
                      "⚠️ dubizzle does not answer. It may be asking for a check, or the Chromium window was closed. "
                      "The exact reason is in the program's window.\n"
                      "The program will try again in a few minutes and write to you when the site answers."),
}


def t(lang, key: str, /, **kw) -> str:
    ru, en = TEXTS[key]
    text = en if lang == "en" else ru
    return text.format(**kw) if kw else text


def seller(value: str, lang) -> str:
    """owner, dealer, private -> text. Anything else is a name from the site and stays as it is."""
    key = f"seller_{value}"
    return t(lang, key) if key in TEXTS else value
