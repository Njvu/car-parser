// Car Parser: search settings and auction lots. Plain JavaScript without libraries.
"use strict";

// ---------- texts ----------

const TEXTS = {
  "en": {
    "pages": "Pages",
    "listings": "Listings",
    "auctions": "Auctions",
    "currency": "Currency",
    "language": "Language",
    "loading": "Loading",
    "no_answer": "The program does not answer. Check that it is running.",
    "bad_answer": "The program answered with an error ({status}).",
    "retry": "Retry",
    "demo_on": "Demo: the lots are made up and nothing is saved.",
    "demo_off": "Leave the demo",
    "demo_saved": "This is a demo, nothing was saved.",
    "demo_sent": "This is a demo, nothing was sent.",
    "save": "Save",
    "saved": "Saved",
    "apply": "Apply",
    "applied": {"one": "Applied, {n} lot", "other": "Applied, {n} lots"},
    "reset": "Reset",
    "unsaved": "Unsaved changes",
    "not_applied": "(changes are not applied)",
    "fix_first": "Correct the marked fields first",
    "brands": "Brands",
    "find_brand": "Find a brand",
    "no_brand": "No such brand in the list.",
    "all_models": "all models",
    "all_except": "all except {n}",
    "some_models": {"one": "{n} model", "other": "{n} models"},
    "pick_models": "choose models",
    "models": "Models",
    "mode_all": "all",
    "mode_only": "only selected",
    "mode_except": "all except selected",
    "models_unknown": "The models of this brand are not known yet.",
    "none_left": "No models are left",
    "model_from": "{model}, year from",
    "model_to": "{model}, year to",
    "countries": "Countries",
    "city": "City in the UAE",
    "any_city": "all cities",
    "gcc": "GCC specs only (UAE)",
    "filters": "Filters",
    "price": "Price, {cur}",
    "price_word": "Price",
    "year": "Year",
    "km": "Mileage, km",
    "mileage": "Mileage",
    "distance": "{n} km",
    "from": "from",
    "to": "to",
    "seller": "Seller",
    "seller_any": "any",
    "seller_owner": "owner",
    "seller_dealer": "dealer",
    "reports": "Notifications",
    "drops": "Report price drops",
    "paused": "Pause: report nothing",
    "where_csv": "Cars that fit are written to data/found.csv, this page does not show them. To get them in Telegram too, add the bot token and the chat id to .env.",
    "where_telegram": "Cars that fit are written to data/found.csv and sent to Telegram, this page does not show them.",
    "send_latest": "Send latest",
    "send_latest_note": "Sends the latest car of every saved brand to Telegram.",
    "sending": "Sending to Telegram: {n}.",
    "no_brands": "No brands are selected, so nothing will be found.",
    "no_sites": "No countries are selected, so no listings are checked.",
    "err_number": "Enter a whole number",
    "err_big": "The number is too large",
    "err_year": "Enter a year from {low} to {high}",
    "err_order": "\"From\" is greater than \"to\"",
    "filter": "Filter",
    "price_note": "The price is the current bid, or Buy now if there is no bid.",
    "damage": "Damage",
    "damage_any": "any",
    "damage_noserious": "no fire, water, rollover or frame",
    "damage_light": "light or none",
    "damage_none": "none or normal wear",
    "when": "Time of sale",
    "when_any": "any",
    "when_24h": "within 24 hours",
    "when_3d": "within 3 days",
    "when_7d": "within 7 days",
    "buy_now_only": "Buy now only",
    "states": "US states",
    "states_note": "With nothing selected all states are shown.",
    "states_empty": "The states appear here together with the lots.",
    "reset_note": "Reset removes the limits and takes the brands from Listings.",
    "lots": {"one": "{n} lot", "other": "{n} lots"},
    "lots_first": "the first {n} are shown",
    "updated": "updated at {time}",
    "sort_by": "Sort by",
    "ascending": "ascending",
    "descending": "descending",
    "photo": "Photo",
    "car": "Car",
    "place": "Place",
    "bid": "Bid",
    "buy_now": "Buy now",
    "sale": "Sale time",
    "open": "Open",
    "not_stated": "not stated",
    "more": "Show {n} more",
    "no_date": "no date yet",
    "started": "has started",
    "in_days": "in {d} d {h} h",
    "in_hours": "in {h} h {m} min",
    "in_minutes": "in {m} min",
    "failed_at": "{name} did not answer, its lots may be missing or out of date. Next try at {time}.",
    "failed_soon": "{name} did not answer, its lots may be missing or out of date. The program will try again soon.",
    "auctions_off": "Auctions are switched off in .env. To see lots, remove off from the AUCTIONS line and restart the program.",
    "lots_none": "No lots yet. They appear when the program has checked the auctions, usually a few minutes after the start.",
    "lots_hidden": "No lots fit the filter right now.",
    "lots_no_brands": "No brands are selected in the filter.",
    "lots_no_sources": "No auctions are selected in the filter."
  },
  "ru": {
    "pages": "Разделы",
    "listings": "Объявления",
    "auctions": "Аукционы",
    "currency": "Валюта",
    "language": "Язык",
    "loading": "Загрузка",
    "no_answer": "Программа не отвечает. Проверьте, запущена ли она.",
    "bad_answer": "Программа ответила ошибкой ({status}).",
    "retry": "Повторить",
    "demo_on": "Демо: лоты придуманы, ничего не сохраняется.",
    "demo_off": "Выйти из демо",
    "demo_saved": "Это демо, ничего не сохранено.",
    "demo_sent": "Это демо, ничего не отправлено.",
    "save": "Сохранить",
    "saved": "Сохранено",
    "apply": "Применить",
    "applied": {"one": "Применено, {n} лот", "few": "Применено, {n} лота", "many": "Применено, {n} лотов", "other": "Применено, {n} лота"},
    "reset": "Сбросить",
    "unsaved": "Есть несохранённые изменения",
    "not_applied": "(изменения не применены)",
    "fix_first": "Сначала исправьте отмеченные поля",
    "brands": "Марки",
    "find_brand": "Найти марку",
    "no_brand": "Такой марки в списке нет.",
    "all_models": "все модели",
    "all_except": "все, кроме {n}",
    "some_models": {"one": "{n} модель", "few": "{n} модели", "many": "{n} моделей", "other": "{n} модели"},
    "pick_models": "выбрать модели",
    "models": "Модели",
    "mode_all": "все",
    "mode_only": "только отмеченные",
    "mode_except": "все, кроме отмеченных",
    "models_unknown": "Модели этой марки пока неизвестны.",
    "none_left": "Не осталось ни одной модели",
    "model_from": "{model}, год от",
    "model_to": "{model}, год до",
    "countries": "Страны",
    "city": "Город в ОАЭ",
    "any_city": "все города",
    "gcc": "Только GCC-спецификация (ОАЭ)",
    "filters": "Фильтры",
    "price": "Цена, {cur}",
    "price_word": "Цена",
    "year": "Год",
    "km": "Пробег, км",
    "mileage": "Пробег",
    "distance": "{n} км",
    "from": "от",
    "to": "до",
    "seller": "Продавец",
    "seller_any": "любой",
    "seller_owner": "владелец",
    "seller_dealer": "дилер",
    "reports": "Уведомления",
    "drops": "Сообщать о снижении цены",
    "paused": "Пауза: ни о чём не сообщать",
    "where_csv": "Подходящие машины пишутся в data/found.csv, на этой странице их нет. Чтобы получать их и в Telegram, впишите в .env токен бота и id чата.",
    "where_telegram": "Подходящие машины пишутся в data/found.csv и приходят в Telegram, на этой странице их нет.",
    "send_latest": "Прислать последние",
    "send_latest_note": "Пришлёт в Telegram последнюю машину каждой сохранённой марки.",
    "sending": "Отправляю в Telegram, машин: {n}.",
    "no_brands": "Марки не выбраны, поэтому ничего не найдётся.",
    "no_sites": "Страны не выбраны, поэтому объявления не проверяются.",
    "err_number": "Введите целое число",
    "err_big": "Слишком большое число",
    "err_year": "Введите год от {low} до {high}",
    "err_order": "«От» больше, чем «до»",
    "filter": "Фильтр",
    "price_note": "Цена здесь текущая ставка, а если ставок нет, то «Купить сразу».",
    "damage": "Повреждения",
    "damage_any": "любые",
    "damage_noserious": "без огня, воды, переворота и рамы",
    "damage_light": "лёгкие или никаких",
    "damage_none": "нет или обычный износ",
    "when": "Время торгов",
    "when_any": "любое",
    "when_24h": "в ближайшие 24 часа",
    "when_3d": "в ближайшие 3 дня",
    "when_7d": "в ближайшие 7 дней",
    "buy_now_only": "Только с ценой «Купить сразу»",
    "states": "Штаты США",
    "states_note": "Если ничего не отмечено, показаны все штаты.",
    "states_empty": "Штаты появятся здесь вместе с лотами.",
    "reset_note": "Сброс убирает ограничения и берёт марки из «Объявлений».",
    "lots": {"one": "{n} лот", "few": "{n} лота", "many": "{n} лотов", "other": "{n} лота"},
    "lots_first": "показаны первые {n}",
    "updated": "обновлено в {time}",
    "sort_by": "Сортировать:",
    "ascending": "по возрастанию",
    "descending": "по убыванию",
    "photo": "Фото",
    "car": "Машина",
    "place": "Место",
    "bid": "Ставка",
    "buy_now": "Купить сразу",
    "sale": "Время торгов",
    "open": "Открыть",
    "not_stated": "нет данных",
    "more": "Показать ещё {n}",
    "no_date": "даты пока нет",
    "started": "уже начались",
    "in_days": "через {d} д {h} ч",
    "in_hours": "через {h} ч {m} мин",
    "in_minutes": "через {m} мин",
    "failed_at": "{name} не ответил, его лотов может не быть или они устарели. Следующая попытка в {time}.",
    "failed_soon": "{name} не ответил, его лотов может не быть или они устарели. Скоро программа попробует снова.",
    "auctions_off": "Аукционы выключены в .env. Чтобы увидеть лоты, уберите off из строки AUCTIONS и перезапустите программу.",
    "lots_none": "Лотов пока нет. Они появятся, когда программа проверит аукционы, обычно через несколько минут после запуска.",
    "lots_hidden": "Под этот фильтр сейчас не подходит ни один лот.",
    "lots_no_brands": "В фильтре не выбрана ни одна марка.",
    "lots_no_sources": "В фильтре не выбран ни один аукцион."
  }
};

// ---------- small helpers ----------

const demo = new URLSearchParams(location.search).get("demo") === "1";
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

let lang = /^(ru|uk|be|kk)\b/i.test(navigator.language) ? "ru" : "en"; // until the settings are loaded
let prefs = null; // the saved settings, as the program returned them
let catalog = null; // brands, sites, cities, auctions, exchange rates

function t(key, vars = {}) {
  let text = TEXTS[lang][key];
  if (typeof text !== "string") text = text[new Intl.PluralRules(lang).select(vars.n)] ?? text.other;
  return text.replace(/\{(\w+)\}/g, (_, name) => (name === "cur" ? prefs?.cur ?? "" : name === "n" ? grouped(vars.n) : vars[name]));
}

const grouped = (number) => number.toLocaleString(lang);

function translate() {
  document.documentElement.lang = lang;
  for (const node of $$("[data-t]")) node.textContent = t(node.dataset.t);
  for (const node of $$("[data-label]")) node.setAttribute("aria-label", t(node.dataset.label));
}

/** Creates an element. Names that are not properties of the element become attributes, onclick and others listeners. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name in node) node[name] = value;
    else node.setAttribute(name, value);
  }
  node.append(...children);
  return node;
}

function setText(node, text) {
  if (node.textContent !== text) node.textContent = text; // the same text again would be read aloud again
}

/** Deep comparison. The order of keys in objects does not matter. */
function same(a, b) {
  if (a === b) return true;
  if (!a || !b || typeof a !== "object" || typeof b !== "object") return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every((key) => key in b && same(a[key], b[key]));
}

async function api(path, body) {
  const options = { signal: AbortSignal.timeout(20000) };
  if (body) Object.assign(options, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  let response;
  let data;
  try {
    response = await fetch(path, options);
    data = await response.json();
  } catch {
    if (!response || response.ok) throw new Error(t("no_answer"));
  }
  if (!response.ok && response.status !== 429) throw new Error(data?.message || t("bad_answer", { status: response.status }));
  return data;
}

/** Runs the jobs one after another: every save first reads the settings and then writes them. */
let queue = Promise.resolve();
function inTurn(job) {
  const result = queue.then(job);
  queue = result.catch(() => {});
  return result;
}

/** Saves some keys. Everything else stays as the program has it now, the auction filter too. */
function savePrefs(changes) {
  return inTurn(async () => {
    const { auc, ...rest } = { ...(await api("/api/me")).prefs, ...changes };
    prefs = (await api("/api/prefs", rest)).prefs;
    problem("");
  });
}

function saveFilter(changes) {
  return inTurn(async () => {
    const { auc } = (await api("/api/me")).prefs;
    const answer = await api("/api/auc", { auc: { ...auc, ...changes } });
    prefs = answer.prefs;
    lots.count = answer.auctions;
    problem("");
  });
}

function problem(text, retry) {
  const node = $("#problem");
  node.hidden = !text;
  node.replaceChildren(text, " ", ...(retry ? [el("button", { type: "button", onclick: retry }, t("retry"))] : []));
}

// ---------- money ----------

const rate = (cur) => (cur === "AED" ? 1 : catalog.rates[cur]); // dirhams for one unit

/** Same rounding as in carbot/money.py: 100 000 000 won do not turn into 99 999 280 on the way to dirhams and back. */
const step = (cur) => (rate(cur) < 1 ? 10 ** Math.ceil(Math.log10(1 / rate(cur))) : 1);
const fromAed = (aed, cur) => Math.round(aed / rate(cur) / step(cur)) * step(cur);
const toAed = (value, cur) => Math.round(value * rate(cur));

function money(value, cur) {
  try {
    return new Intl.NumberFormat(lang, { style: "currency", currency: cur, maximumFractionDigits: 0 }).format(value);
  } catch {
    return `${grouped(value)} ${cur}`;
  }
}

/** "1 000 000", "1,000,000" or "1000000" -> number, empty -> null, anything else -> NaN. */
function readNumber(text) {
  const digits = text.replace(/\s/g, "");
  if (!digits) return null;
  if (/^\d{1,3}([.,]\d{3})+$/.test(digits)) return Number(digits.replace(/[.,]/g, ""));
  return /^\d+$/.test(digits) ? Number(digits) : NaN;
}

// ---------- forms ----------

const YEARS = { low: 1950, high: new Date().getFullYear() + 1 };
const HIGHEST = { p: 1e10, y: YEARS.high, k: 1e8 }; // price in dirhams, year, kilometres

function wrongNumber(kind, value) {
  if (value === null) return "";
  if (Number.isNaN(value)) return "err_number";
  if (kind === "y") return value < YEARS.low || value > YEARS.high ? "err_year" : "";
  return value > HIGHEST[kind] ? "err_big" : "";
}

/** Errors of the fields "from" and "to": their own ones or, if both are fine, the wrong order. */
function rangeErrors(codes, low, high) {
  return !codes.some(Boolean) && low !== null && high !== null && low > high ? ["err_order", "err_order"] : codes;
}

/** A form over a part of the settings. It keeps only what was changed here, so saving never touches the rest. */
class Form {
  constructor(node, saved) {
    this.node = node;
    this.saved = saved; // function: the part of the settings as it is saved
    this.edits = {};
    this.errors = new Set();
    this.bad = {}; // fields with a text that is not a number
    this.message = null;
    this.brands = new BrandTable(this, $(".brands", node));
    this.limits = ["p", "y", "k"].map((kind) => this.limit(kind));
    $(".limits", node).append(...this.limits.map((row) => row.node));
    node.addEventListener("input", (event) => this.read(event.target));
  }

  get dirty() {
    return Object.keys(this.edits).length > 0 || this.errors.size > 0;
  }

  get(key) {
    return key in this.edits ? this.edits[key] : this.saved()[key];
  }

  set(key, value) {
    if (same(value, this.saved()[key])) delete this.edits[key];
    else this.edits[key] = value;
  }

  /** Reads the field that was changed. */
  read(field) {
    const { key, list } = field.dataset;
    if (list) {
      const picked = $$(`[data-list="${list}"]`, this.node).filter((box) => box.checked).map((box) => box.value);
      this.set(list, list === "st" ? picked.sort() : picked);
    } else if (key) {
      this.set(key, field.type === "checkbox" ? field.checked : field.value);
    }
    this.note();
  }

  /** Two fields "from" and "to" for the price, the year or the mileage. */
  limit(kind) {
    const error = el("span", { className: "error" });
    const field = (key) => el("input", { inputMode: "numeric", autocomplete: "off", name: key, oninput: () => type(key) });
    const keys = [`${kind}min`, `${kind}max`];
    const inputs = keys.map(field);

    const type = (key) => {
      const value = readNumber(inputs[keys.indexOf(key)].value);
      const inAed = kind !== "p" || !value ? value : toAed(value, prefs.cur);
      this.bad[key] = wrongNumber(kind, inAed);
      // shown prices are rounded: the number from the other field or the saved one again means exactly the same price
      const known = [this.get(keys.find((name) => name !== key)), this.saved()[key]];
      const equal = known.find((price) => price !== null && this.shown(kind, price) === value);
      if (!this.bad[key]) this.set(key, equal ?? inAed);
      check();
    };
    const check = () => {
      const [low, high] = keys.map((key) => this.get(key));
      this.fail(kind, error, rangeErrors(keys.map((key) => this.bad[key]), low, high), inputs);
    };
    const show = () => {
      for (const key of keys) if (this.bad[key]) type(key); // the price may be fine in another currency
      keys.forEach((key, i) => {
        const value = this.get(key);
        const text = value === null ? "" : this.shown(kind, value);
        if (!this.bad[key]) inputs[i].value = kind === "y" || text === "" ? text : grouped(text);
      });
      check();
    };
    const title = { p: "price", y: "year", k: "km" }[kind];
    const node = el("div", { className: "row", role: "group", "data-label": title },
      el("span", { "data-t": title }),
      el("div", { className: "range" }, ...inputs.map((input, i) =>
        el("label", {}, el("span", { "data-t": ["from", "to"][i] }), " ", input))),
      error);
    return { node, show };
  }

  shown(kind, value) {
    return kind === "p" ? fromAed(value, prefs.cur) : value;
  }

  /** Shows the first of the errors next to the fields, codes[i] belongs to inputs[i]. Without codes the error goes away. */
  fail(id, place, codes = [], inputs = []) {
    const code = codes.find(Boolean);
    if (code) this.errors.add(id);
    else this.errors.delete(id);
    setText(place, code ? t(code, YEARS) : "");
    place.id = `${this.node.id}-${id}`;
    inputs.forEach((input, i) => {
      input.setAttribute("aria-invalid", String(Boolean(codes[i])));
      input.setAttribute("aria-describedby", place.id);
    });
  }

  /** Puts the current values into the fields. */
  show() {
    const marked = this.errors.size > 0;
    for (const field of $$("[data-key]", this.node)) {
      const value = this.get(field.dataset.key);
      if (field.type === "checkbox") field.checked = value;
      else field.value = value;
    }
    for (const box of $$("[data-list]", this.node)) box.checked = this.get(box.dataset.list).includes(box.value);
    for (const row of this.limits) row.show();
    this.brands.show();
    this.note(!marked || this.errors.size > 0); // no marked fields any more: no request to correct them
  }

  /** Drops the changes. */
  clear() {
    this.edits = {};
    this.bad = {};
    this.errors.clear();
    this.message = null;
    this.brands.build();
  }

  say(message, error = false) {
    this.message = message;
    const node = $(".status", this.node);
    node.classList.toggle("error", error);
    setText(node, message ? message() : this.dirty ? t("unsaved") : "");
  }

  /** The line next to the buttons. An answer about saving stays there until the next change. */
  note(keep = false) {
    this.say(keep ? this.message : null, keep && $(".status", this.node).classList.contains("error"));
    drawNotes();
  }

  /** Checks the form and saves it with save(changes). */
  async submit(save, done) {
    if (this.busy) return false;
    if (this.errors.size) {
      this.say(() => t("fix_first"), true);
      this.brands.openErrors();
      $('[aria-invalid="true"]', this.node)?.focus();
      return false;
    }
    if (demo) {
      this.say(() => t("demo_saved"));
      return false;
    }
    this.busy = true;
    const sent = { ...this.edits };
    const before = this.saved();
    try {
      await save(sent);
      // what was changed while the program was answering is still not saved, a return to the old value too
      for (const key of Object.keys(sent)) {
        if (!(key in this.edits)) this.set(key, before[key]);
        else if (this.edits[key] === sent[key]) delete this.edits[key];
      }
      this.message = this.dirty ? null : done;
      $(".status", this.node).classList.remove("error");
      showAll();
      return true;
    } catch (error) {
      this.say(() => error.message, true);
      return false;
    } finally {
      this.busy = false;
    }
  }
}

// ---------- brands and models ----------

class BrandTable {
  constructor(form, box) {
    this.form = form;
    this.rows = [];
    this.find = el("input", { "data-label": "find_brand", autocomplete: "off", oninput: () => this.filter() });
    this.find.addEventListener("keydown", (event) => event.key === "Enter" && event.preventDefault());
    this.body = el("tbody");
    this.nothing = el("p", { className: "note", "data-t": "no_brand", hidden: true });
    box.append(this.find, el("table", {}, this.body), this.nothing);
  }

  /** The brands that are switched on go first. */
  build() {
    const on = this.form.get("b");
    const brands = [...catalog.brands].sort((a, b) => (b.slug in on) - (a.slug in on));
    this.rows = brands.map((brand) => brandRow(this.form, brand));
    this.body.replaceChildren(...this.rows.flatMap((row) => row.nodes));
    this.filter();
  }

  show() {
    this.find.placeholder = t("find_brand");
    for (const row of this.rows) row.show();
  }

  filter() {
    const text = this.find.value.trim().toLowerCase();
    for (const row of this.rows) row.fit(row.name.includes(text));
    this.nothing.hidden = this.rows.some((row) => !row.nodes[0].hidden);
  }

  openErrors() {
    if (this.find.value && $('[aria-invalid="true"]', this.body)) {
      this.find.value = "";
      this.filter();
    }
    for (const row of this.rows) if ($('[aria-invalid="true"]', row.nodes[1])) row.open(true);
  }
}

/** A row with a brand and, under it, a hidden row with its models. */
function brandRow(form, brand) {
  let shownModels = false;
  let fits = true;
  let last = "*"; // the choice of models to return to when the brand is switched on again
  let ticks = []; // the same for the selected models
  let models = [];

  const rule = () => form.get("b")[brand.slug];
  const picked = () => (last === "*" ? ticks : Object.values(last)[0]);
  const mode = () => (last === "*" ? "*" : Object.keys(last)[0]);

  function setRule(value) {
    const all = { ...form.get("b") };
    if (value) all[brand.slug] = value;
    else delete all[brand.slug];
    form.set("b", all);
    show();
    form.note();
  }

  const box = el("input", { type: "checkbox", value: brand.slug, onchange: () => setRule(box.checked ? last : null) });
  const link = el("button", { type: "button", className: "link", "aria-expanded": "false", onclick: () => open(!shownModels) });
  const error = el("span", { className: "error" });
  const cell = el("td", { colSpan: 2 });
  const panel = el("tr", { className: "models", hidden: true }, cell);
  const row = el("tr", {},
    el("td", {}, el("label", { className: "tick" }, box, el("span", {}, brand.name)), error),
    el("td", {}, link));

  function open(yes) {
    if (yes && !models.length && brand.models.length) fill();
    shownModels = yes;
    link.setAttribute("aria-expanded", String(yes));
    show();
    fit(fits);
  }

  function fit(yes) {
    fits = yes;
    row.hidden = !yes;
    panel.hidden = !yes || !shownModels;
  }

  // Builds the list of models when it is opened for the first time
  const select = el("select", { onchange: () => setRule(select.value === "*" ? "*" : { [select.value]: picked() }) },
    el("option", { value: "*", "data-t": "mode_all" }), el("option", { value: "only", "data-t": "mode_only" }),
    el("option", { value: "except", "data-t": "mode_except" }));

  function fill() {
    models = brand.models.map((model) => modelRow(model));
    cell.append(el("p", {}, el("label", {}, el("span", { "data-t": "models" }), " ", select)), el("ul", {}, ...models.map((m) => m.node)));
    translate();
  }

  function modelRow({ slug, name }) {
    const key = `${brand.slug}/${slug}`;
    const place = el("span", { className: "error" });
    const tick = el("input", { type: "checkbox", value: slug, onchange: () => {
      const slugs = picked().filter((other) => other !== slug);
      setRule({ [mode()]: tick.checked ? [...slugs, slug].sort() : slugs });
    } });
    const years = [0, 1].map(() => el("input", { inputMode: "numeric", autocomplete: "off", maxLength: 4, oninput: () => type() }));

    function type() {
      const values = years.map((input) => readNumber(input.value));
      check(values);
      if (form.errors.has(key)) return;
      const all = { ...form.get("ym") };
      if (values.some((value) => value !== null)) all[key] = values;
      else delete all[key];
      form.set("ym", all);
    }
    function check(values) {
      form.fail(key, place, rangeErrors(values.map((value) => wrongNumber("y", value)), ...values), years);
    }
    return {
      node: el("li", {}, el("label", { className: "tick" }, tick, el("span", {}, name)), ...years, place),
      show() {
        const on = picked().includes(slug);
        const wanted = Boolean(rule()) && (mode() === "*" || (mode() === "only") === on);
        tick.hidden = mode() === "*";
        tick.checked = on;
        years.forEach((input, i) => {
          input.disabled = !wanted;
          input.placeholder = t(i ? "to" : "from");
          input.setAttribute("aria-label", t(i ? "model_to" : "model_from", { model: name }));
          if (!wanted || !form.errors.has(key)) input.value = form.get("ym")[key]?.[i] ?? "";
        });
        if (!wanted) form.fail(key, place, [], years);
        else if (form.errors.has(key)) check(years.map((input) => readNumber(input.value)));
      },
    };
  }

  function show() {
    const now = rule();
    if (now) last = now;
    ticks = picked();
    const count = picked().length;
    const nothing = mode() === "only" ? !count : mode() === "except" && brand.models.every((m) => picked().includes(m.slug));
    box.checked = Boolean(now);
    link.textContent = !now ? t("pick_models") : mode() === "*" || (mode() === "except" && !count) ? t("all_models")
      : t(mode() === "only" ? "some_models" : "all_except", { n: count });
    link.setAttribute("aria-label", `${brand.name}: ${link.textContent}`);
    form.fail(brand.slug, error, now && nothing ? ["none_left"] : [], [select]);
    select.value = mode();
    for (const model of models) model.show();
    if (!brand.models.length) cell.textContent = t("models_unknown");
  }

  return { nodes: [row, panel], name: `${brand.name} ${brand.slug}`.toLowerCase(), show, fit, open };
}

// ---------- listings ----------

const search = new Form($("#search"), () => prefs);
const filter = new Form($("#filter"), () => prefs.auc);
let telegram = false;

const tick = (list, value, ...label) =>
  el("label", { className: "tick" }, el("input", { type: "checkbox", value, "data-list": list }), el("span", {}, ...label));

/** Lists that come from the program: countries, cities, currencies, auctions. */
function buildLists() {
  $("#cur").replaceChildren(...["AED", ...Object.keys(catalog.rates)].map((cur) => el("option", {}, cur)));
  $("#sources").replaceChildren(...catalog.auctions.map(({ key, name }) => tick("src", key, name)));
}

/** Names of countries and cities depend on the language. */
function nameLists() {
  const box = $("#sites");
  if (box.lang === lang && box.children.length) return;
  box.lang = lang;
  const name = (item, key) => item[lang === "en" ? `${key}En` : key];
  box.replaceChildren(...catalog.sites.map((site) => tick("sites", site.key, `${name(site, "country")} (${site.name})`)));
  $("#city select").replaceChildren(el("option", { value: "any" }, t("any_city")),
    ...catalog.cities.map((city) => el("option", { value: city.slug }, name(city, "name"))));
}

/** Notes and fields that depend on what is chosen in the forms. */
function drawNotes() {
  const uae = search.get("sites").includes("dubizzle");
  $("#uae").hidden = !uae;
  $("#city").hidden = catalog.cities.length < 2;
  $("#where").textContent = t(telegram ? "where_telegram" : "where_csv");
  $("#last").hidden = !telegram;
  setText($("#empty"), !Object.keys(search.get("b")).length ? t("no_brands") : !search.get("sites").length ? t("no_sites") : "");
  $("#not-applied").hidden = !filter.dirty;
}

async function sendLatest() {
  const node = $("#last .note");
  delete node.dataset.t;
  if (demo) return setText(node, t("demo_sent"));
  try {
    const answer = await api(`/api/last?lang=${lang}`, {});
    setText(node, answer.message || t("sending", { n: answer.sent }));
  } catch (error) {
    setText(node, error.message);
  }
}

/** Currency and language are saved at once and on their own, other changes on the page stay unsaved. */
async function choose(key, value) {
  try {
    if (demo) prefs = { ...prefs, [key]: value };
    else await savePrefs({ [key]: value });
  } catch (error) {
    problem(error.message);
  }
  showAll();
}

// ---------- auction lots ----------

const BATCH = 50;
const lotKey = (lot) => `${lot.source}/${lot.lot_id}`;
const lotPrice = (lot) => lot.bid || lot.buy_now;
const COLUMNS = { sale: (lot) => lot.sale_at || null, year: (lot) => lot.year, km: (lot) => lot.km, price: (lot) => {
  const value = lotPrice(lot) * rate(lot.currency);
  return Number.isFinite(value) && value > 0 ? value : null;
} };

const lots = { data: null, at: 0, asked: 0, error: "", limit: BATCH, sort: "sale", up: true, rows: new Map() };

const webAddress = (url) => (/^https?:\/\//i.test(url) ? url : "");
const clock = (seconds) => new Date(seconds * 1000).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });

const opened = Math.round(Date.now() / 1000);
async function demoLots() {
  const data = await api("demo.json");
  return { ...data, items: data.items.map((lot) => ({ ...lot, sale_at: lot.sale_in && opened + lot.sale_in })) };
}

async function loadLots() {
  const turn = ++lots.asked;
  let data = null;
  let error = "";
  try {
    data = await (demo ? demoLots() : api("/api/auctions"));
  } catch (problem) {
    error = problem.message;
  }
  if (turn !== lots.asked) return; // a newer request is on its way
  lots.error = error;
  if (data) {
    Object.assign(lots, { data, at: Date.now() });
    problem("");
  }
  drawLots();
}

/** "in 2 d 5 h" */
function saleIn(at) {
  const minutes = Math.ceil(at - Date.now() / 1000) / 60;
  if (!at) return t("no_date");
  if (minutes <= 0) return t("started");
  const [d, h, m] = [Math.floor(minutes / 1440), Math.floor(minutes / 60) % 24, Math.floor(minutes) % 60];
  return d ? t("in_days", { d, h }) : h ? t("in_hours", { h, m }) : t("in_minutes", { m: Math.max(m, 1) });
}

function lotRow(lot) {
  const title = lot.title.replace(new RegExp(`^${lot.year}\\s+`), "");
  const gap = () => el("span", { className: "note" }, t("not_stated"));
  // the line may break after a slash: "Biohazard/Chemical"
  const words = (text) => (text ? text.split("/").flatMap((part, i) => (i ? ["/", el("wbr"), part] : [part])) : [gap()]);
  const price = (value) => {
    if (!value) return [];
    if (lot.currency === prefs.cur || !rate(lot.currency)) return [money(value, lot.currency)];
    return [money(fromAed(value * rate(lot.currency), prefs.cur), prefs.cur), " ", el("small", {}, money(value, lot.currency))];
  };
  const photo = el("span");
  if (webAddress(lot.photo)) {
    photo.append(el("img", { loading: "lazy", alt: "", width: 96, height: 64, onerror: (event) => event.target.remove(), src: lot.photo }));
  }
  const left = el("small");
  const day = { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };
  const bid = price(lot.bid);
  const row = el("tr", {},
    el("td", { className: "photo" }, photo),
    el("td", { className: "year num" }, String(lot.year ?? "")),
    el("td", { className: "title" }, el("span", {}, lot.year ? `${lot.year} ` : ""), title, " ", el("small", {}, lot.sourceName)),
    el("td", { className: "num" }, lot.km === null ? gap() : t("distance", { n: lot.km })),
    el("td", { className: "words" }, ...words(lot.damage)),
    el("td", { className: "words" }, ...words(lot.location)),
    el("td", { className: "num", "data-name": t("bid") }, ...(bid.length ? bid : [gap()])),
    el("td", { className: "num", "data-name": t("buy_now") }, ...price(lot.buy_now)),
    el("td", { className: "sale" }, lot.sale_at ? new Date(lot.sale_at * 1000).toLocaleString(lang, day) : "", " ", left),
    el("td", { className: "open" }, ...(webAddress(lot.url) ? [el("a", { href: lot.url, target: "_blank", rel: "noopener noreferrer",
      "aria-label": `${t("open")}: ${lot.title}, ${lot.sourceName}` }, t("open"))] : [])));
  const tickTime = () => setText(left, saleIn(lot.sale_at));
  tickTime();
  return { row, tickTime };
}

function sortedLots() {
  const value = COLUMNS[lots.sort];
  const sign = lots.up ? 1 : -1;
  return lots.data.items.map((lot) => ({ lot, value: value(lot) })) // lots without a value are always at the end
    .sort((a, b) => (a.value === null) - (b.value === null) || sign * (a.value - b.value)).map(({ lot }) => lot);
}

/** Puts the rows in place without moving what is on the screen. Rows of unchanged lots are not made again. */
function placeRows(items, still) {
  const body = $(".lots tbody");
  const look = `${lang} ${prefs.cur} ${rate(prefs.cur)}`;
  const rows = new Map();
  for (const lot of items) {
    const version = look + JSON.stringify(lot);
    const old = lots.rows.get(lotKey(lot));
    rows.set(lotKey(lot), old?.version === version ? old : { version, ...lotRow(lot) });
  }
  lots.rows = rows;
  const wanted = [...rows.values()].map(({ row }) => row);
  const kept = new Set(wanted);
  const anchor = still && scrollY > 0 && [...body.children].find((row) => kept.has(row) && row.getBoundingClientRect().bottom > 0);
  const before = anchor && anchor.getBoundingClientRect().top;
  for (const row of [...body.children]) if (!kept.has(row)) row.remove();
  wanted.forEach((row, i) => body.children[i] !== row && body.insertBefore(row, body.children[i] ?? null));
  if (anchor) scrollBy(0, anchor.getBoundingClientRect().top - before);
}

/** Why the list is empty. */
function emptyReason() {
  const auc = prefs.auc;
  if (!Object.keys(auc.b).length) return "lots_no_brands";
  if (!auc.src.length) return "lots_no_sources";
  const limits = ["pmin", "pmax", "ymin", "ymax", "kmin", "kmax"].some((key) => auc[key] !== null)
    || auc.dmg !== "any" || auc.when !== "any" || auc.bn || auc.st.length || Object.keys(auc.ym).length
    || Object.values(auc.b).some((rule) => rule !== "*");
  return limits ? "lots_hidden" : "lots_none";
}

function drawStates(states) {
  const known = states.map(({ code }) => code);
  const picked = filter.get("st");
  const all = [...states, ...picked.filter((code) => !known.includes(code)).map((code) => ({ code, count: 0 }))];
  const box = $("#states");
  const version = JSON.stringify(all);
  if (box.dataset.version !== version) {
    const focused = box.contains(document.activeElement) && document.activeElement.value;
    box.dataset.version = version;
    box.replaceChildren(...all.map(({ code, count }) => tick("st", code, `${code} `, el("span", { className: "note" }, grouped(count)))));
    for (const input of $$("input", box)) {
      input.checked = picked.includes(input.value);
      if (input.value === focused) input.focus({ preventScroll: true });
    }
  }
  $("#states-note").textContent = t(all.length ? "states_note" : "states_empty");
}

function drawLots(still = true) {
  if (!prefs) return;
  const { data, error } = lots;
  const message = $("#message");
  const items = data ? data.items : [];
  const off = data && !data.sources.length;
  $("#count").textContent = ` (${grouped(data ? data.count : lots.count)})`;
  message.classList.toggle("error", Boolean(error));
  const text = error || (!data ? t("loading") : off ? t("auctions_off") : items.length ? "" : t(emptyReason()));
  if (message.dataset.text !== text) {
    message.dataset.text = text;
    message.replaceChildren(text, " ", ...(error ? [el("button", { type: "button", onclick: loadLots }, t("retry"))] : []));
  }
  $("#filter-box").hidden = !catalog.auctions.length;
  $("#found").hidden = !items.length;
  if (!data) return;

  const now = Date.now() / 1000;
  $("#failed").replaceChildren(...data.sources.filter((source) => source.failed).map((source) => el("p", { className: "error" },
    t(source.next > now ? "failed_at" : "failed_soon", { name: source.name, time: clock(source.next) }))));
  drawStates(data.states);

  $("#total").replaceChildren(t("lots", { n: data.count }), " ", el("span", { className: "note" },
    (items.length < data.count ? `${t("lots_first", { n: items.length })}, ` : "") + t("updated", { time: clock(lots.at / 1000) })));
  $("#sort").value = lots.sort;
  $("#direction").textContent = t(lots.up ? "ascending" : "descending");
  const sorted = sortedLots();
  placeRows(sorted.slice(0, lots.limit), still);
  drawHead();
  const rest = sorted.length - lots.limit;
  $("#more").hidden = rest <= 0;
  $("#more").textContent = t("more", { n: Math.min(rest, BATCH) });
}

function drawHead() {
  const names = [["", "photo"], ["year", "year"], ["", "car"], ["km", "mileage"], ["", "damage"], ["", "place"], ["price", "bid"],
    ["", "buy_now"], ["sale", "sale"], ["", ""]];
  const head = $(".lots thead tr");
  if (!head.children.length) {
    head.append(...names.map(([key, name]) => el("th", { scope: "col", className: ["year", "km", "price"].includes(key) || name === "buy_now" ? "num" : "" },
      key ? el("button", { type: "button", className: "link", "data-t": name, onclick: () => sortBy(key, lots.sort === key ? !lots.up : true) })
        : el("span", name ? { "data-t": name } : {}))));
    translate();
  }
  names.forEach(([key], i) => {
    if (key && key === lots.sort) head.children[i].setAttribute("aria-sort", lots.up ? "ascending" : "descending");
    else head.children[i].removeAttribute("aria-sort");
  });
}

function sortBy(key, up) {
  Object.assign(lots, { sort: key, up });
  drawLots(false);
}

function showMore() {
  const next = lots.limit;
  lots.limit += BATCH;
  drawLots();
  if ($("#more").hidden) $("a", $(".lots tbody").children[next])?.focus({ preventScroll: true });
}

async function applyFilter() {
  if (!(await filter.submit(saveFilter, () => t("applied", { n: lots.count })))) return;
  lots.limit = BATCH;
  await loadLots();
}

/** The filter without limits and with the brands of the listings. It is applied with the button, like any other change. */
function resetFilter() {
  filter.clear();
  const plain = { my: prefs.my, b: prefs.b, ym: prefs.ym, dmg: "any", when: "any", bn: false, st: [],
    src: catalog.auctions.map((auction) => auction.key) };
  for (const key of ["pmin", "pmax", "ymin", "ymax", "kmin", "kmax"]) plain[key] = null;
  for (const [key, value] of Object.entries(plain)) filter.set(key, value);
  filter.brands.build();
  filter.show();
}

// ---------- the page ----------

/** Shows the saved settings and the changes made on the page in the chosen language and currency. */
function showAll() {
  lang = prefs.lang in TEXTS ? prefs.lang : "en";
  translate();
  $(".choice").hidden = false;
  $("#cur").value = prefs.cur;
  $("#lang").value = lang;
  nameLists();
  search.show();
  filter.show();
  drawLots();
  route();
}

function route() {
  const auctions = location.hash === "#auctions";
  for (const link of $$("nav a")) {
    if ((link.hash === "#auctions") === auctions) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (!prefs) return;
  search.node.hidden = auctions;
  $("#lots").hidden = !auctions;
  document.title = `${t(auctions ? "auctions" : "listings")} | Car Parser`;
}

async function start() {
  translate();
  problem("");
  $("#loading").hidden = false;
  try {
    const [first, me] = await Promise.all([api("/catalog.json"), api("/api/me")]);
    catalog = first;
    ({ prefs, telegram } = me);
    lots.count = me.auctions;
    lang = prefs.lang in TEXTS ? prefs.lang : lang;
    buildLists();
    search.clear();
    filter.clear();
    showAll();
    loadLots();
  } catch (error) {
    problem(error.message, start);
  }
  $("#loading").hidden = true;
}

$("#demo").hidden = !demo;
$("#cur").addEventListener("change", (event) => choose("cur", event.target.value));
$("#lang").addEventListener("change", (event) => choose("lang", event.target.value));
$("#last button").addEventListener("click", sendLatest);
$("#sort").addEventListener("change", (event) => sortBy(event.target.value, true));
$("#direction").addEventListener("click", () => sortBy(lots.sort, !lots.up));
$("#more").addEventListener("click", showMore);
search.node.addEventListener("submit", (event) => {
  event.preventDefault();
  search.submit(savePrefs, () => t("saved"));
});
search.node.addEventListener("reset", (event) => {
  event.preventDefault();
  search.clear();
  search.show();
});
filter.node.addEventListener("submit", (event) => {
  event.preventDefault();
  applyFilter();
});
filter.node.addEventListener("reset", (event) => {
  event.preventDefault();
  resetFilter();
});
addEventListener("hashchange", () => {
  route();
  scrollTo(0, 0);
});
addEventListener("beforeunload", (event) => {
  if (!demo && (search.dirty || filter.dirty)) event.preventDefault();
});

// The list is renewed quietly: an empty one every minute, a filled one every two minutes
let minutes = 0;
setInterval(() => {
  minutes += 1;
  for (const { tickTime } of lots.rows.values()) tickTime();
  if (prefs && !document.hidden && (!lots.data?.items.length || minutes % 2 === 0)) loadLots();
}, 60000);
document.addEventListener("visibilitychange", () => {
  if (prefs && !document.hidden && Date.now() - lots.at > 60000) loadLots();
});

route();
start();
