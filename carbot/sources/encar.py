"""Encar (Korea): one search for all brands, newest first."""
import json
import logging
import re
from datetime import datetime, timedelta, timezone

from carbot.brands import MAKES
from carbot.parser import Car
from carbot.sources import Source, SourceError
from carbot.sources.autotrader import build_id, number

BASE = "https://car.encar.com"
NAMES = {m.slug: m.encar for m in MAKES.values() if m.encar}  # brand -> Manufacturer field
BY_NAME = {name: slug for slug, name in NAMES.items()}
MODELS = {"카이엔": "Cayenne", "마칸": "Macan", "파나메라": "Panamera", "타이칸": "Taycan",
          "박스터": "Boxster", "카이맨": "Cayman", "컬리넌": "Cullinan", "고스트": "Ghost",
          "팬텀": "Phantom", "레이스": "Wraith", "던": "Dawn", "스펙터": "Spectre", "로마": "Roma",
          "포르토피노": "Portofino", "푸로산게": "Purosangue", "캘리포니아": "California", "루쏘": "Lusso",
          "마이바흐": "Maybach", "클래스": "Class", "랭글러": "Wrangler", "그랜드 체로키": "Grand Cherokee",
          "체로키": "Cherokee", "스프린터": "Sprinter", "레니게이드": "Renegade", "컴패스": "Compass", "페라리": "Ferrari",
          "벤츠": "Mercedes-Benz", "포르쉐": "Porsche", "더 뉴": "", "뉴": "", "카레라": "Carrera",
          "카브리올레": "Cabriolet", "쿠페": "Coupe", "아방가르드": "Avantgarde", "리미티드": "Limited",
          "12 칠린드리": "12 Cilindri", "칠린드리": "Cilindri", "베를리네타": "Berlinetta", "스파이더": "Spider",
          # Lamborghini, Bentley, McLaren, Aston Martin, Maserati, Bugatti
          "우루스": "Urus", "우라칸": "Huracan", "아벤타도르": "Aventador", "레부엘토": "Revuelto",
          "가야르도": "Gallardo", "테메라리오": "Temerario", "무르시엘라고": "Murcielago",
          "플라잉스퍼": "Flying Spur", "플라잉 스퍼": "Flying Spur", "컨티넨탈": "Continental", "벤테이가": "Bentayga",
          "뮬산": "Mulsanne", "아투라": "Artura", "엘바": "Elva", "세나": "Senna", "밴티지": "Vantage",
          "뱅퀴시": "Vanquish", "라피드": "Rapide", "슈퍼레제라": "Superleggera", "볼란테": "Volante",
          "르반떼": "Levante", "기블리": "Ghibli", "콰트로포르테": "Quattroporte", "그레칼레": "Grecale",
          "그란투리스모": "GranTurismo", "그란카브리오": "GranCabrio", "시론": "Chiron", "베이론": "Veyron",
          # BMW, Audi, Land Rover
          "시리즈": " Series", "e-트론": "e-tron", "레인지로버 스포츠": "Range Rover Sport",
          "레인지로버 벨라": "Range Rover Velar", "레인지로버 이보크": "Range Rover Evoque", "레인지로버": "Range Rover",
          "디스커버리 스포츠": "Discovery Sport", "디스커버리": "Discovery", "디펜더": "Defender", "프리랜더": "Freelander",
          # Cadillac, Lincoln, Jaguar, Alfa Romeo, Lotus, Tesla, Polestar
          "에스컬레이드": "Escalade", "리릭": "Lyriq", "스빌": "Seville", "드빌": "DeVille", "에비에이터": "Aviator",
          "노틸러스": "Nautilus", "코세어": "Corsair", "네비게이터": "Navigator", "타운카": "Town Car",
          "다임러": "Daimler", "브레라": "Brera", "줄리아": "Giulia", "줄리에타": "Giulietta", "스텔비오": "Stelvio",
          "토날레": "Tonale", "에미라": "Emira", "엘레트라": "Eletre", "에보라": "Evora", "엑시지": "Exige",
          "엘리스": "Elise", "에메야": "Emeya", "모델 Y": "Model Y", "모델 3": "Model 3", "모델 X": "Model X",
          "모델 S": "Model S", "사이버트럭": "Cybertruck", "폴스타": "Polestar"}
REGIONS = dict(zip("서울 경기 인천 부산 대구 대전 광주 울산 세종 강원 충북 충남 전북 전남 경북 경남 제주".split(),
                   "Seoul Gyeonggi Incheon Busan Daegu Daejeon Gwangju Ulsan Sejong Gangwon Chungbuk Chungnam Jeonbuk Jeonnam Gyeongbuk Gyeongnam Jeju".split()))
log = logging.getLogger(__name__)


def translate(text: str, table=MODELS) -> str:
    for key in sorted(table, key=len, reverse=True):
        text = text.replace(key, table[key])
    return re.sub(r'\s+', ' ', text).strip()


def parse_list(data: dict) -> list[Car]:
    try:
        queries = data["pageProps"]["initialState"]["ryvussApi"]["queries"]
        items = next(v["data"]["SearchResults"] for k, v in queries.items() if k.startswith("getCarNormal("))
        if not isinstance(items, list):
            raise TypeError("SearchResults")
    except (KeyError, TypeError, StopIteration, AttributeError) as exc:
        raise SourceError("Encar: missing SearchResults") from exc
    out = []
    for item in items:
        slug = BY_NAME.get(item.get("Manufacturer"))
        if not slug or item.get("SellType") != "일반" or not item.get("Id"):
            continue
        model = translate(item.get("ModelGroup") or item.get("Model") or "")
        badge = translate(item.get("Badge") or "")
        price = number(item.get("Price"))
        year = number(item.get("FormYear")) or ((number(item.get("Year")) or 0) // 100 or None)
        photos = sorted(item.get("Photos") or [], key=lambda p: number(p.get("ordering")) or 0)
        out.append(Car(id=str(item["Id"]), title=" ".join(filter(None, (MAKES[slug].name, model, badge))),
                       make=MAKES[slug].name, model=model, price=price * 10000 if price else None, year=year,
                       km=number(item.get("Mileage")), specs=badge, seller="dealer", seller_type="DL",
                       location=translate(item.get("OfficeCityState") or "", REGIONS),
                       url=f"https://fem.encar.com/cars/detail/{item['Id']}",
                       photos=["https://ci.encar.com" + p["location"] for p in photos if p.get("location", "").startswith("/")][:10],
                       brand_slug=slug, site="encar", currency="KRW"))
    return out


def parse_detail(html: str, now: datetime | None = None) -> int:
    try:
        match = re.search(r'__PRELOADED_STATE__\s*=\s*(\{.*?\})\s*</script>', html, re.S)
        manage = json.loads(match.group(1))["cars"]["base"]["manage"]
        def date(value):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone(timedelta(hours=9)))
        registered = date(manage["registDateTime"])
        first = date(manage["firstAdvertisedDateTime"])
        now = now or datetime.now(timezone.utc)
        return int((registered if manage.get("reRegistered") or now - registered > timedelta(hours=72) else first).timestamp())
    except (AttributeError, ValueError, KeyError, TypeError) as exc:
        raise SourceError("Encar: missing detail dates") from exc


class Encar(Source):
    key = "encar"
    interval = 25.0

    def __init__(self, proxy: str | None = None):
        super().__init__(proxy)
        self.build = None
        self.warned = set()

    async def _build(self):
        response = await self.http.get(BASE + "/list/car")
        if response.status_code != 200:
            raise SourceError(f"Encar: HTTP {response.status_code}")
        self.build = build_id(response.text)

    async def poll(self, brands: list[str]) -> dict[str, list[Car] | Exception]:
        supported = list(dict.fromkeys(b for b in brands if b in NAMES))
        for brand in set(brands) - NAMES.keys() - self.warned:
            log.warning("Encar: %s is not supported here, skipping it", brand)
            self.warned.add(brand)
        if not supported:
            return {}
        try:
            await self.start()
            if not self.build:
                await self._build()
            names = [NAMES[b] for b in supported]
            inner = "._.".join(f"Manufacturer.{n}" for n in names)
            action = f"(And.Hidden.N._.(C.CarType.A._.{('Manufacturer.' + names[0] + '.') if len(names) == 1 else '(Or.' + inner + '.)'}))"
            search = json.dumps({"type": "car", "action": action, "toggle": {}, "layer": "", "sort": "CreatedDate"}, ensure_ascii=False, separators=(",", ":"))
            for attempt in range(2):
                response = await self.http.get(f"{BASE}/_next/data/{self.build}/list/car.json", params={"page": 1, "search": search}, headers={"x-nextjs-data": "1"})
                if response.status_code == 404 and not attempt:
                    await self._build()
                    continue
                if response.status_code != 200:
                    raise SourceError(f"Encar: HTTP {response.status_code}")
                try:
                    cars = parse_list(response.json())
                except ValueError as exc:
                    raise SourceError("Encar: invalid JSON") from exc
                result = {b: [] for b in supported}
                for car in cars:
                    if car.brand_slug in result:
                        result[car.brand_slug].append(car)
                return result
        except Exception as exc:
            return {b: exc for b in supported}

    async def enrich(self, car: Car) -> Car:
        try:
            await self.start()
            response = await self.http.get(car.url)
            if response.status_code == 200:
                car.created_at = parse_detail(response.text)
        except Exception:
            pass
        return car
