"""Brands you can switch on in the app and their codes on every site.

The key is the dubizzle slug (/motors/used-cars/<slug>/), it is also stored in the settings and in the database.
None or an empty tuple means that the site does not have the brand."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Make:
    slug: str  # dubizzle slug, the common key of the brand
    name: str  # shown in the app
    default: bool = False  # switched on at the first start
    autotrader: int | None = None  # id of the make on autotrader.ca (mmmv parameter)
    encar: str | None = None  # Manufacturer field on Encar, in Korean
    carsensor: tuple[str, ...] = ()  # brand codes on Carsensor (BRDC)
    names: tuple[str, ...] = ()  # how the sites spell the brand


MAKES: dict[str, Make] = {m.slug: m for m in (
    Make("ferrari", "Ferrari", True, 27, "페라리", ("FE",), ("Ferrari", "フェラーリ")),
    Make("rolls-royce", "Rolls-Royce", True, 61, "롤스로이스", ("RR",), ("Rolls-Royce", "ロールスロイス")),
    Make("bugatti", "Bugatti", True, 15, None, ("BG",), ("Bugatti", "ブガッティ")),
    Make("koenigsegg", "Koenigsegg", True, 51781, None, (), ("Koenigsegg",)),
    Make("porsche", "Porsche", True, 57, "포르쉐", ("PO",), ("Porsche", "ポルシェ")),
    Make("mercedes-benz", "Mercedes-Benz", True, 47, "벤츠", ("ME", "AM", "MM", "AG"),
         ("Mercedes-Benz", "メルセデス・ベンツ", "メルセデスＡＭＧ", "メルセデスAMG", "メルセデス・マイバッハ", "ＡＭＧ")),
    # The rest is off by default. Maybach here means the old 57/62, the sites list Mercedes-Maybach under Mercedes-Benz.
    Make("lamborghini", "Lamborghini", False, 41, "람보르기니", ("LG",), ("Lamborghini", "ランボルギーニ")),
    Make("bentley", "Bentley", False, 11, "벤틀리", ("BE",), ("Bentley", "ベントレー")),
    Make("mclaren", "McLaren", False, 51519, "맥라렌", ("ML",), ("McLaren", "マクラーレン")),
    Make("aston-martin", "Aston Martin", False, 8, "애스턴마틴", ("AS",), ("Aston Martin", "アストンマーティン")),
    Make("pagani", "Pagani", False, None, None, (), ("Pagani",)),
    Make("maserati", "Maserati", False, 45, "마세라티", ("MS",), ("Maserati", "マセラティ")),
    Make("maybach", "Maybach", False, 16348, "마이바흐", ("MY",), ("Maybach", "マイバッハ")),
    Make("bmw", "BMW", False, 13, "BMW", ("BM", "AL"), ("BMW", "ＢＭＷ", "BMWアルピナ", "ＢＭＷアルピナ")),
    Make("audi", "Audi", False, 9, "아우디", ("AD",), ("Audi", "アウディ")),
    Make("land-rover", "Land Rover", False, 15641, "랜드로버", ("LR",), ("Land Rover", "ランドローバー")),
    Make("lexus", "Lexus", False, 43, "렉서스", ("LE", "UL"), ("Lexus", "レクサス", "米国レクサス")),
    Make("genesis", "Genesis", False, 51885, "제네시스", (), ("Genesis",)),
    Make("cadillac", "Cadillac", False, 17, "캐딜락", ("CA",), ("Cadillac", "キャデラック")),
    Make("lincoln", "Lincoln", False, 14890, "링컨", ("LI",), ("Lincoln", "リンカーン")),
    Make("infiniti", "Infiniti", False, 16355, "인피니티", ("UI",), ("Infiniti", "米国インフィニティ")),
    Make("jaguar", "Jaguar", False, 37, "재규어", ("JA",), ("Jaguar", "ジャガー")),
    Make("alfa-romeo", "Alfa Romeo", False, 6, "알파 로메오", ("AF",), ("Alfa Romeo", "アルファ ロメオ", "アルファロメオ")),
    Make("lotus", "Lotus", False, 44, "로터스", ("RO",), ("Lotus", "ロータス")),
    Make("tesla", "Tesla", False, 51520, "테슬라", ("TS",), ("Tesla", "テスラ")),
    Make("volvo", "Volvo", False, 73, "볼보", ("VO",), ("Volvo", "ボルボ")),
    Make("polestar", "Polestar", False, 51817, "폴스타", (), ("Polestar",)),
    Make("lucid", "Lucid", False, 51921, None, (), ("Lucid",)),
    Make("acura", "Acura", False, 16356, "어큐라", ("UA",), ("Acura", "米国アキュラ")),
)}

# mobile.de: number of the make (ms=<number>;;; in the search address)
MOBILEDE: dict[str, int] = {
    "ferrari": 8600, "rolls-royce": 21600, "bugatti": 4350, "koenigsegg": 13450, "porsche": 20100,
    "mercedes-benz": 17200, "lamborghini": 14600, "bentley": 3100, "mclaren": 137, "aston-martin": 1700,
    "pagani": 149, "maserati": 16600, "maybach": 16700, "bmw": 3500, "audi": 1900, "land-rover": 14800,
    "lexus": 15200, "genesis": 270, "cadillac": 4700, "lincoln": 15500, "infiniti": 11650, "jaguar": 12400,
    "alfa-romeo": 900, "lotus": 15900, "tesla": 135, "volvo": 25100, "polestar": 4, "lucid": 32172, "acura": 375,
}

DEFAULT_BRANDS = [m.slug for m in MAKES.values() if m.default]
