"""Carsensor (Japan): newest listings of each brand, page by page while there are listings posted today."""
import asyncio
import html
import logging
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from carbot.brands import MAKES
from carbot.parser import Car
from carbot.sources import Source, SourceError

BASE = "https://www.carsensor.net"
MAX_PAGES = 10  # pages per brand in one pass
PAUSE = 1.0  # seconds between requests
CODES = {m.slug: m.carsensor for m in MAKES.values() if m.carsensor}  # brand -> BRDC codes
NAMES = {n: m.slug for m in MAKES.values() if m.carsensor for n in m.names}  # brand on the card -> our brand
MODELS = {"カイエン": "Cayenne", "マカン": "Macan", "パナメーラ": "Panamera", "タイカン": "Taycan",
          "ボクスター": "Boxster", "ケイマン": "Cayman", "カリナン": "Cullinan", "ゴースト": "Ghost",
          "ファントム": "Phantom", "レイス": "Wraith", "ドーン": "Dawn", "スペクター": "Spectre",
          "ローマ": "Roma", "プロサングエ": "Purosangue", "ポルトフィーノ": "Portofino",
          "カリフォルニア": "California", "ラングラー": "Wrangler", "グランドチェロキー": "Grand Cherokee",
          "チェロキー": "Cherokee", "コンパス": "Compass", "レネゲード": "Renegade", "クラス": "-Class",
          "クーペ": " Coupe", "カブリオレ": " Cabriolet", "シューティングブレーク": " Shooting Brake",
          # Lamborghini, Bentley, McLaren, Aston Martin, Maserati, Bugatti
          "ウルス": "Urus", "ウラカン": "Huracan", "アヴェンタドール": "Aventador", "レヴエルト": "Revuelto",
          "テメラリオ": "Temerario", "ガヤルド": "Gallardo", "ムルシエラゴ": "Murcielago", "ステラート": " Sterrato",
          "ベンテイガ": "Bentayga", "コンチネンタルフライングスパー": "Continental Flying Spur",
          "コンチネンタルGTC": "Continental GTC", "コンチネンタルGT": "Continental GT", "コンチネンタル": "Continental",
          "フライングスパー": "Flying Spur", "ミュルザンヌ": "Mulsanne", "アルナージ": "Arnage", "アズール": "Azure",
          "ブルックランズ": "Brooklands", "アルトゥーラ": "Artura", "セナ": "Senna", "エルバ": "Elva",
          "DBSスーパーレッジェーラ": "DBS Superleggera", "スーパーレッジェーラ": " Superleggera",
          "V8ヴァンテージ": "Vantage", "V12ヴァンキッシュ": "Vanquish", "ヴァンテージ": "Vantage",
          "ヴァンキッシュ": "Vanquish", "ラピード": "Rapide", "ヴィラージュ": "Virage", "ヴォランテ": " Volante",
          "レヴァンテ": "Levante", "ギブリ": "Ghibli", "グレカーレ": "Grecale", "グラントゥーリズモ": "GranTurismo",
          "グランカブリオ": "GranCabrio", "クアトロポルテ": "Quattroporte", "チェロ": " Cielo",
          "シロン": "Chiron", "ヴェイロン": "Veyron", "マイバッハ": "Maybach",
          # BMW (and Alpina), Audi
          **{f"{n}シリーズ": f"{n} Series" for n in range(1, 9)}, "アクティブツアラー": " Active Tourer",
          "グランツアラー": " Gran Tourer", "グランクーペ": " Gran Coupe", "ツーリング": " Touring", "カブリオ": " Cabrio",
          "スポーツバック": " Sportback", "アバント": " Avant", "セダン": " Sedan", "ロードスター": " Roadster",
          "スパイダー": " Spider", "コンバーチブル": " Convertible",
          # Land Rover
          "レンジローバースポーツ": "Range Rover Sport", "レンジローバーイヴォーク": "Range Rover Evoque",
          "レンジローバーヴェラール": "Range Rover Velar", "レンジローバー": "Range Rover", "ディフェンダー": "Defender",
          "ディスカバリースポーツ": "Discovery Sport", "ディスカバリー": "Discovery", "フリーランダー": "Freelander",
          # Lexus, Cadillac, Lincoln, Infiniti
          "ハイブリッド": " Hybrid", "エスカレード": "Escalade", "フリートウッド": "Fleetwood", "デ・ビル": "DeVille",
          "エルドラド": "Eldorado", "セビル": "Seville", "クロスオーバー": " Crossover", "スポーツワゴン": " Sport Wagon",
          "ナビゲーター": "Navigator", "タウンカー": "Town Car", "アビエーター": "Aviator", "マークLT": "Mark LT",
          "ターボR": "Turbo R",
          # Jaguar, Alfa Romeo, Lotus, Tesla, Volvo
          "Fペイス": "F-Pace", "Eペイス": "E-Pace", "Iペイス": "I-Pace", "Fタイプ": "F-Type", "Eタイプ": "E-Type",
          "スポーツブレイク": " Sportbrake", "ジュリエッタ": "Giulietta", "ジュリア": "Giulia", "ジュニア": "Junior",
          "ミト": "MiTo", "ステルヴィオ": "Stelvio", "トナーレ": "Tonale", "アルファブレラ": "Brera", "ブレラ": "Brera",
          "アルファスパイダー": "Spider", "アルファGT": "Alfa GT", **{f"アルファ{n}": n for n in ("145", "147", "155", "156", "159", "164", "166")},
          "アルフェッタ": "Alfetta", "エリーゼ": "Elise", "エミーラ": "Emira", "エキシージ": "Exige", "エヴォーラ": "Evora",
          "ヨーロッパ": "Europa", "エレトレ": "Eletre", "エメヤ": "Emeya", "エラン": "Elan",
          "モデル3": "Model 3", "モデルY": "Model Y", "モデルS": "Model S", "モデルX": "Model X",
          "サイバートラック": "Cybertruck", "クロスカントリー": " Cross Country", "イレブン": "Eleven",
          # Ferrari, Rolls-Royce (old models and prefixes)
          "12チリンドリ": "12 Cilindri", "イタリア": " Italia", "トリブート": " Tributo", "スクーデリア": " Scuderia",
          "スーパーファスト": " Superfast", "ベルリネッタ": " Berlinetta", "ブラックバッジ": "Black Badge ",
          "シルバーレイス": "Silver Wraith", "シルバースパー": "Silver Spur", "シルバーシャドウ": "Silver Shadow",
          "シルバースピリット": "Silver Spirit", "シルバーセラフ": "Silver Seraph", "コーニッシュ": "Corniche"}
PREFIXES = ("Black Badge ",)  # "Black Badge Cullinan" is a Cullinan
MODEL_NAMES = sorted({v for v in MODELS.values() if v[:1].isalnum() and v not in PREFIXES}, key=len, reverse=True)
BODY = ("Coupe", "Cabriolet")
PREFECTURES = dict(zip("北海道 青森県 岩手県 宮城県 秋田県 山形県 福島県 茨城県 栃木県 群馬県 埼玉県 千葉県 東京都 神奈川県 新潟県 富山県 石川県 福井県 山梨県 長野県 岐阜県 静岡県 愛知県 三重県 滋賀県 京都府 大阪府 兵庫県 奈良県 和歌山県 鳥取県 島根県 岡山県 広島県 山口県 徳島県 香川県 愛媛県 高知県 福岡県 佐賀県 長崎県 熊本県 大分県 宮崎県 鹿児島県 沖縄県".split(),
                       "Hokkaido Aomori Iwate Miyagi Akita Yamagata Fukushima Ibaraki Tochigi Gunma Saitama Chiba Tokyo Kanagawa Niigata Toyama Ishikawa Fukui Yamanashi Nagano Gifu Shizuoka Aichi Mie Shiga Kyoto Osaka Hyogo Nara Wakayama Tottori Shimane Okayama Hiroshima Yamaguchi Tokushima Kagawa Ehime Kochi Fukuoka Saga Nagasaki Kumamoto Oita Miyazaki Kagoshima Okinawa".split()))
CASSETTE = re.compile(r'<div class="cassette js_listTableCassette" id="([A-Z0-9]+)_cas"')
log = logging.getLogger(__name__)


def text(value):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', value))).strip()


def one(pattern, block):
    match = re.search(pattern, block, re.S)
    return text(match.group(1)) if match else ""


def translate(value, table):
    for key in sorted(table, key=len, reverse=True):
        value = value.replace(key, table[key])
    return value


def blocks(page):
    marks = list(CASSETTE.finditer(page))
    return [(m.group(1), page[m.start():marks[i + 1].start() if i + 1 < len(marks) else m.start() + 40000]) for i, m in enumerate(marks)]


def has_today(page: str, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone(timedelta(hours=9)))
    now = now.astimezone(timezone(timedelta(hours=9)))
    today = f"{now.month}/{now.day}"
    return any(one(r'<span class="labelIcon--data">(.*?)</span>', block) == today for _, block in blocks(page))


def labels(page: str) -> dict[str, str]:
    """Listing id -> day of posting as on the card ("12/6")."""
    return {cid: one(r'<span class="labelIcon--data">(.*?)</span>', block) for cid, block in blocks(page)}


def fresh_days(now: datetime | None = None) -> set[str]:
    """Days that count as fresh: today in Japan, plus yesterday during the first two hours after midnight.
    The site shows only the day of posting, so anything older is not reported as new."""
    now = (now or datetime.now(timezone(timedelta(hours=9)))).astimezone(timezone(timedelta(hours=9)))
    days = {f"{now.month}/{now.day}"}
    if now.hour < 2:
        before = now - timedelta(days=1)
        days.add(f"{before.month}/{before.day}")
    return days


def price(kind, block):
    match = re.search(rf'{kind}__mainPriceNum">([\d,]+)</span>(?:\s*<span class="{kind}__subPriceNum">(\.\d+)</span>)?', block)
    return int(Decimal(match.group(1).replace(',', '') + (match.group(2) or '')) * 10000) if match else None


def parse_list(page: str, brand: str | None = None) -> list[Car]:
    """brand is the one we asked for: a card with an unknown spelling goes to it, a card of another brand is skipped.
    Leasing cards have a different layout and are skipped too."""
    out = []
    for cid, block in blocks(page):
        make = one(r'<div class="cassetteMain__carInfoContainer">.*?</div>\s*<p>(.*?)</p>\s*<div class="cassetteMain__titleWrapper">', block)
        slug = NAMES.get(make) or (brand if make and brand in MAKES else None)
        if not slug or (brand and slug != brand):
            continue
        english = MAKES[slug].name
        title = one(r'<h3 class="cassetteMain__title">(.*?)</h3>', block)
        translated = re.sub(r'(\d)([A-Z][a-z])', r'\1 \2', translate(title, MODELS)).replace("  ", " ")
        base = translated
        for prefix in PREFIXES:
            base = base.removeprefix(prefix)
        words = base.split()
        model = words[0] if words else ""
        class_match = re.match(r'([A-Za-z0-9]+-Class)', model)
        if class_match:
            model = class_match.group(1)
        # A translated model may contain spaces (e.g. Grand Cherokee).
        for name in MODEL_NAMES:
            if base.startswith(name):
                model = name
                break
        if len(words) > 1 and words[1] in BODY:
            model = f"{model} {words[1]}"  # "GLC Coupe" is glc-coupe in the catalog
        specs = dict((text(k), text(v)) for k, v in re.findall(r'<dt class="specList__title[^"]*">(.*?)</dt>\s*<dd class="specList__data[^"]*">(.*?)</dd>', block, re.S))
        year = re.search(r'\d{4}', specs.get('年式', ''))
        mileage = re.search(r'([\d,.]+)\s*(万)?\s*km', specs.get('走行距離', ''), re.I)
        km = int(Decimal(mileage.group(1).replace(',', '')) * (10000 if mileage.group(2) else 1)) if mileage else None
        photo = re.search(r'data-original="(//[^"]+_001L?\.(?:JPG|jpg))"', block)
        area = one(r'<div class="cassetteSub__area">(.*?)</div>', block)
        out.append(Car(id=cid, title=(english + ' ' + translated)[:120], make=english, model=model,
                       price=price('totalPrice', block) or price('basePrice', block), year=int(year.group()) if year else None,
                       km=km, specs='', seller='dealer', seller_type='DL', location=translate(area, PREFECTURES),
                       url=f'{BASE}/usedcar/detail/{cid}/index.html', photos=['https:' + photo.group(1)] if photo else [],
                       brand_slug=slug, site='carsensor', currency='JPY'))
    return out


class Carsensor(Source):
    key = 'carsensor'
    interval = 150.0

    def __init__(self, proxy: str | None = None):
        super().__init__(proxy)
        self.warned = set()
        self.requests = 0  # requests in this pass: there is a pause before each one but the first

    async def poll(self, brands: list[str]) -> dict[str, list[Car] | Exception]:
        supported = list(dict.fromkeys(b for b in brands if b in CODES))
        for brand in set(brands) - CODES.keys() - self.warned:
            log.warning('Carsensor: %s is not supported here, skipping it', brand)
            self.warned.add(brand)
        if not supported:
            return {}
        result = {}
        self.requests = 0
        for brand in supported:  # one by one: a common search would not fit the fresh cars of popular brands
            try:
                await self.start()
                result[brand] = await self.latest(brand)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                result[brand] = exc
        return result

    async def latest(self, brand: str) -> list[Car]:
        """Pages of the brand (newest first) while they have a listing posted today in Japan, at least one page."""
        codes = '*'.join(CODES[brand])
        cars, seen = [], set()
        days = fresh_days()
        for page in range(1, MAX_PAGES + 1):
            if self.requests:
                await asyncio.sleep(PAUSE)
            self.requests += 1
            path = '/usedcar/search.php' if page == 1 else f'/usedcar/index{page}.html'
            params = {'BRDC': codes, 'SORT': '19'}
            if page == 1:
                params['STID'] = 'CS210610'
            response = await self.http.get(BASE + path, params=params)
            if response.status_code != 200:
                raise SourceError(f'Carsensor: HTTP {response.status_code}')
            page_cars = parse_list(response.text, brand)
            dates = labels(response.text)
            if not page_cars and not re.search(r'(?:0\s*</span>\s*台|該当する物件はありません|検索結果がありません)', response.text):
                raise SourceError('Carsensor: missing listings')
            for car in page_cars:
                if car.id not in seen and dates.get(car.id) in days:
                    cars.append(car)
                    seen.add(car.id)
            if not has_today(response.text):
                break
        return cars
