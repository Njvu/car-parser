"""Spare list of models for every brand in carbot/brands.py.

Models are normally read from the brand page on dubizzle. Rare brands have few models there or none at all, so the
catalog is filled up from this table. Slugs follow dubizzle: "g-class", "range-rover-sport", "911". A model name from
another site turns into the same slug (Catalog.model_slug), so listings from all sites meet in one model."""

FALLBACK_MODELS: dict[str, list[tuple[str, str]]] = {
    "ferrari": [
        ("12cilindri", "12Cilindri"), ("849-testarossa", "849 Testarossa"), ("amalfi", "Amalfi"),
        ("296-gtb", "296 GTB"), ("296-gts", "296 GTS"), ("purosangue", "Purosangue"), ("roma", "Roma"),
        ("roma-spider", "Roma Spider"), ("sf90-stradale", "SF90 Stradale"), ("sf90-spider", "SF90 Spider"),
        ("f80", "F80"), ("daytona", "Daytona"), ("monza", "Monza"), ("812-superfast", "812 Superfast"),
        ("812-gts", "812 GTS"), ("f8-tributo", "F8 Tributo"), ("f8-spider", "F8 Spider"), ("portofino", "Portofino"),
        ("488-gtb", "488 GTB"), ("488-spider", "488 Spider"), ("488-pista", "488 Pista"),
        ("gtc4-lusso", "GTC4 Lusso"), ("f12-berlinetta", "F12 Berlinetta"), ("ff", "FF"), ("laferrari", "LaFerrari"),
        ("la-ferrari-aperta", "LaFerrari Aperta"), ("458-italia", "458 Italia"), ("458-spider", "458 Spider"),
        ("california", "California"), ("california-t", "California T"),
        ("599", "599"), ("612-scaglietti", "612 Scaglietti"), ("f430", "F430"), ("360", "360"), ("355", "F355"),
        ("ferrari-enzo", "Enzo"), ("f50", "F50"), ("f40", "F40"), ("testarossa", "Testarossa"),
        ("246-dino", "246 Dino"),
    ],
    "rolls-royce": [
        ("spectre", "Spectre"), ("cullinan", "Cullinan"), ("cullinan-series-ii", "Cullinan Series II"),
        ("ghost", "Ghost"), ("ghost-extended", "Ghost Extended"), ("ghost-series-ii", "Ghost Series II"),
        ("phantom", "Phantom"), ("phantom-extended", "Phantom Extended"), ("phantom-series-ii", "Phantom Series II"),
        ("phantom-coupe", "Phantom Coupe"), ("phantom-drophead-coupe", "Phantom Drophead Coupe"),
        ("wraith", "Wraith"), ("dawn", "Dawn"), ("silver-seraph", "Silver Seraph"), ("silver-spur", "Silver Spur"),
        ("silver-shadow", "Silver Shadow"), ("corniche", "Corniche"),
        # old models: Silver Wraith is not Wraith, Silver Ghost is not Ghost
        ("silver-spirit", "Silver Spirit"), ("silver-cloud", "Silver Cloud"), ("silver-dawn", "Silver Dawn"),
        ("silver-wraith", "Silver Wraith"), ("silver-ghost", "Silver Ghost"),
        # coachbuilt one-offs
        ("boat-tail", "Boat Tail"), ("droptail", "Droptail"), ("sweptail", "Sweptail"),
    ],
    "bugatti": [
        ("tourbillon", "Tourbillon"), ("w16-mistral", "W16 Mistral"), ("bolide", "Bolide"),
        ("centodieci", "Centodieci"), ("divo", "Divo"), ("chiron", "Chiron"), ("chiron-sport", "Chiron Sport"),
        ("chiron-pur-sport", "Chiron Pur Sport"), ("super-sport", "Super Sport"), ("veyron", "Veyron"),
        ("grand-sport", "Grand Sport"), ("grand-sport-vitesse", "Grand Sport Vitesse"), ("eb110", "EB110"),
    ],
    "koenigsegg": [
        ("gemera", "Gemera"), ("cc850", "CC850"), ("jesko", "Jesko"), ("jesko-absolut", "Jesko Absolut"),
        ("regera", "Regera"), ("one-1", "One:1"), ("agera", "Agera"), ("agera-r", "Agera R"),
        ("agera-rs", "Agera RS"), ("ccxr", "CCXR"), ("ccx", "CCX"), ("ccr", "CCR"), ("cc8s", "CC8S"),
    ],
    "porsche": [
        ("911", "911"), ("718", "718"), ("boxster", "Boxster"), ("cayman", "Cayman"), ("cayenne", "Cayenne"),
        ("macan", "Macan"), ("panamera", "Panamera"), ("taycan", "Taycan"), ("918", "918 Spyder"),
        ("carrera-gt", "Carrera GT"), ("959", "959"), ("968", "968"), ("944", "944"), ("928", "928"),
        ("924", "924"), ("914", "914"), ("912", "912"), ("356", "356"),
    ],
    "mercedes-benz": [
        ("a-class", "A-Class"), ("b-class", "B-Class"), ("c-class", "C-Class"), ("cla-class", "CLA"),
        ("cle-class", "CLE"), ("cls-class", "CLS"), ("e-class", "E-Class"), ("s-class", "S-Class"),
        ("g-class", "G-Class"), ("gla-class", "GLA"), ("glb-class", "GLB"), ("glc-class", "GLC"),
        ("glc-coupe", "GLC Coupe"), ("gle-class", "GLE"), ("gle-coupe", "GLE Coupe"), ("gls-class", "GLS"),
        ("sl-class", "SL"), ("amg-gt", "AMG GT"), ("eqa", "EQA"), ("eqb", "EQB"), ("eqc", "EQC"), ("eqe", "EQE"),
        ("eqs", "EQS"), ("eqg", "EQG"), ("eqv", "EQV"), ("v-class", "V-Class"), ("vito", "Vito"),
        ("sprinter", "Sprinter"), ("x-class", "X-Class"), ("slc-class", "SLC"), ("slk-class", "SLK"),
        ("sls", "SLS AMG"), ("slr", "SLR McLaren"), ("cl-class", "CL-Class"), ("clk-class", "CLK"),
        ("m-class", "M-Class"), ("gl-class", "GL-Class"), ("glk", "GLK"), ("r-class", "R-Class"),
    ],
    "lamborghini": [
        ("revuelto", "Revuelto"), ("temerario", "Temerario"), ("urus", "Urus"), ("huracan", "Huracan"),
        ("aventador", "Aventador"), ("sian", "Sian"), ("countach", "Countach"), ("centenario", "Centenario"),
        ("veneno", "Veneno"), ("reventon", "Reventon"), ("murcielago", "Murcielago"), ("gallardo", "Gallardo"),
        ("diablo", "Diablo"), ("lm002", "LM002"), ("miura", "Miura"),
    ],
    "bentley": [
        ("bentayga", "Bentayga"), ("continental-gt", "Continental GT"), ("continental-gtc", "Continental GTC"),
        ("flying-spur", "Flying Spur"), ("batur", "Batur"), ("bacalar", "Bacalar"),
        ("continental-supersports", "Continental Supersports"), ("mulsanne", "Mulsanne"), ("arnage", "Arnage"),
        ("azure", "Azure"),
    ],
    "mclaren": [
        ("w1", "W1"), ("artura", "Artura"), ("750s", "750S"), ("gts", "GTS"), ("765lt", "765LT"), ("720s", "720S"),
        ("gt", "GT"), ("620r", "620R"), ("600lt", "600LT"), ("570s", "570S"), ("570gt", "570GT"), ("540c", "540C"),
        ("675lt", "675LT"), ("650s", "650S"), ("mp4-12c", "MP4-12C"), ("elva", "Elva"), ("speedtail", "Speedtail"),
        ("senna", "Senna"), ("p1", "P1"), ("f1", "F1"), ("solus-gt", "Solus GT"),
    ],
    "aston-martin": [
        ("db12", "DB12"), ("dbx", "DBX"), ("vantage", "Vantage"), ("vanquish", "Vanquish"), ("valhalla", "Valhalla"),
        ("valkyrie", "Valkyrie"), ("valour", "Valour"), ("dbs", "DBS"), ("db11", "DB11"), ("rapide", "Rapide"),
        ("db9", "DB9"), ("virage", "Virage"), ("lagonda", "Lagonda"), ("one-77", "One-77"), ("db7", "DB7"),
        ("db5", "DB5"),
    ],
    "pagani": [
        ("utopia", "Utopia"), ("utopia-roadster", "Utopia Roadster"), ("huayra", "Huayra"),
        ("huayra-roadster", "Huayra Roadster"), ("huayra-bc", "Huayra BC"),
        ("huayra-roadster-bc", "Huayra Roadster BC"), ("huayra-r", "Huayra R"), ("imola", "Imola"),
        ("zonda", "Zonda"), ("zonda-f", "Zonda F"), ("zonda-cinque", "Zonda Cinque"), ("zonda-r", "Zonda R"),
    ],
    "maserati": [
        ("grecale", "Grecale"), ("granturismo", "GranTurismo"), ("grancabrio", "GranCabrio"), ("mc20", "MC20"),
        ("mc20-cielo", "MC20 Cielo"), ("mcpura", "MCPura"), ("gt2-stradale", "GT2 Stradale"),
        ("levante", "Levante"), ("ghibli", "Ghibli"), ("quattroporte", "Quattroporte"), ("mc12", "MC12"),
    ],
    # 57 and 62 are the old brand, dubizzle also lists Mercedes-Maybach (S, GLS, EQS SUV, SL) here.
    "maybach": [
        ("s-class", "S-Class"), ("gls-class", "GLS"), ("eqs-suv", "EQS SUV"), ("sl-class", "SL"),
        ("62", "62"), ("62s", "62 S"), ("57", "57"), ("57s", "57 S"),
    ],
    "bmw": [
        ("1-series", "1 Series"), ("2-series", "2 Series"), ("3-series", "3 Series"), ("4-series", "4 Series"),
        ("5-series", "5 Series"), ("6-series", "6 Series"), ("7-series", "7 Series"), ("8-series", "8 Series"),
        ("x1", "X1"), ("x2", "X2"), ("x3", "X3"), ("x4", "X4"), ("x5", "X5"), ("x6", "X6"), ("x7", "X7"),
        ("xm", "XM"), ("z4", "Z4"), ("m2", "M2"), ("m3", "M3"), ("m4", "M4"), ("m5", "M5"), ("m8", "M8"),
        ("x3-m", "X3 M"), ("x4-m", "X4 M"), ("x5-m", "X5 M"), ("x6-m", "X6 M"), ("i4", "i4"), ("i5", "i5"),
        ("i7", "i7"), ("ix", "iX"), ("ix1", "iX1"), ("ix3", "iX3"), ("i3", "i3"), ("i8", "i8"),
    ],
    "audi": [
        ("a3", "A3"), ("a4", "A4"), ("a5", "A5"), ("a6", "A6"), ("a7", "A7"), ("a8", "A8"), ("q3", "Q3"),
        ("q5", "Q5"), ("q7", "Q7"), ("q8", "Q8"), ("q4-e-tron", "Q4 e-tron"), ("q6-e-tron", "Q6 e-tron"),
        ("q8-e-tron", "Q8 e-tron"), ("a6-e-tron", "A6 e-tron"), ("e-tron", "e-tron"), ("e-tron-gt", "e-tron GT"),
        ("rs-e-tron-gt", "RS e-tron GT"), ("r8", "R8"), ("tt", "TT"), ("s3", "S3"), ("s4", "S4"), ("s5", "S5"),
        ("s6", "S6"), ("s7", "S7"), ("s8", "S8"), ("sq5", "SQ5"), ("sq7", "SQ7"), ("sq8", "SQ8"), ("rs3", "RS3"),
        ("rs4", "RS4"), ("rs5", "RS5"), ("rs6", "RS6"), ("rs7", "RS7"), ("rs-q3", "RS Q3"), ("rs-q8", "RS Q8"),
    ],
    "land-rover": [
        ("range-rover", "Range Rover"), ("range-rover-sport", "Range Rover Sport"),
        ("range-rover-velar", "Range Rover Velar"), ("range-rover-evoque", "Range Rover Evoque"),
        ("defender", "Defender"), ("discovery", "Discovery"), ("discovery-sport", "Discovery Sport"),
        ("freelander", "Freelander"),
    ],
    "lexus": [
        ("lx", "LX"), ("gx", "GX"), ("rx", "RX"), ("tx", "TX"), ("nx", "NX"), ("ux", "UX"), ("lbx", "LBX"),
        ("rz", "RZ"), ("tz", "TZ"), ("es", "ES"), ("is", "IS"), ("ls", "LS"), ("gs", "GS"), ("ct", "CT"),
        ("lm", "LM"), ("lc", "LC"), ("rc", "RC"), ("rc-f", "RC F"), ("lfa", "LFA"),
    ],
    "genesis": [
        ("g70", "G70"), ("g80", "G80"), ("electrified-g80", "Electrified G80"), ("g90", "G90"), ("gv60", "GV60"),
        ("gv70", "GV70"), ("electrified-gv70", "Electrified GV70"), ("gv80", "GV80"), ("gv80-coupe", "GV80 Coupe"),
        ("eq900", "EQ900"),
    ],
    "cadillac": [
        ("escalade", "Escalade"), ("escalade-esv", "Escalade ESV"), ("escalade-iq", "Escalade IQ"),
        ("ct4", "CT4"), ("ct4-v", "CT4-V"), ("ct5", "CT5"), ("ct5-v", "CT5-V"), ("ct6", "CT6"), ("xt4", "XT4"),
        ("xt5", "XT5"), ("xt6", "XT6"), ("lyriq", "Lyriq"), ("optiq", "Optiq"), ("vistiq", "Vistiq"),
        ("celestiq", "Celestiq"), ("ats", "ATS"), ("ats-v", "ATS-V"), ("cts", "CTS"), ("cts-v", "CTS-V"),
        ("xts", "XTS"), ("srx", "SRX"),
    ],
    "lincoln": [
        ("navigator", "Navigator"), ("aviator", "Aviator"), ("nautilus", "Nautilus"), ("corsair", "Corsair"),
        ("continental", "Continental"), ("mkz", "MKZ"), ("mkx", "MKX"), ("mkc", "MKC"), ("mks", "MKS"),
        ("mkt", "MKT"), ("town-car", "Town Car"),
    ],
    "infiniti": [
        ("qx80", "QX80"), ("qx60", "QX60"), ("qx65", "QX65"), ("qx55", "QX55"), ("qx50", "QX50"),
        ("qx70", "QX70"), ("qx56", "QX56"), ("qx30", "QX30"), ("q30", "Q30"), ("q50", "Q50"), ("q60", "Q60"),
        ("q70", "Q70"), ("jx", "JX"), ("fx", "FX"), ("ex", "EX"), ("g", "G"), ("m", "M"),
    ],
    "jaguar": [
        ("f-pace", "F-Pace"), ("e-pace", "E-Pace"), ("i-pace", "I-Pace"), ("f-type", "F-Type"), ("xe", "XE"),
        ("xf", "XF"), ("xj", "XJ"), ("xk", "XK"), ("e-type", "E-Type"), ("xj220", "XJ220"),
    ],
    "alfa-romeo": [
        ("giulia", "Giulia"), ("stelvio", "Stelvio"), ("tonale", "Tonale"), ("junior", "Junior"),
        ("33-stradale", "33 Stradale"), ("4c", "4C"), ("8c", "8C"), ("giulietta", "Giulietta"), ("mito", "MiTo"),
        ("brera", "Brera"), ("spider", "Spider"),
    ],
    "lotus": [
        ("emira", "Emira"), ("eletre", "Eletre"), ("emeya", "Emeya"), ("evija", "Evija"), ("evora", "Evora"),
        ("exige", "Exige"), ("elise", "Elise"), ("3-eleven", "3-Eleven"), ("esprit", "Esprit"),
    ],
    "tesla": [
        ("model-s", "Model S"), ("model-3", "Model 3"), ("model-x", "Model X"), ("model-y", "Model Y"),
        ("cybertruck", "Cybertruck"), ("roadster", "Roadster"),
    ],
    "volvo": [
        ("xc90", "XC90"), ("xc60", "XC60"), ("xc40", "XC40"), ("xc70", "XC70"), ("ex90", "EX90"), ("ex60", "EX60"),
        ("ex40", "EX40"), ("ex30", "EX30"), ("ec40", "EC40"), ("c40", "C40"), ("es90", "ES90"), ("s90", "S90"),
        ("s60", "S60"), ("s80", "S80"), ("v90", "V90"), ("v90-cross-country", "V90 Cross Country"), ("v60", "V60"),
        ("v40", "V40"), ("c30", "C30"), ("c70", "C70"),
    ],
    # Sites write just the number, Catalog.model_slug drops the word Polestar.
    "polestar": [
        ("1", "Polestar 1"), ("2", "Polestar 2"), ("3", "Polestar 3"), ("4", "Polestar 4"), ("5", "Polestar 5"),
    ],
    "lucid": [
        ("air", "Air"), ("gravity", "Gravity"),
    ],
    "acura": [
        ("mdx", "MDX"), ("rdx", "RDX"), ("adx", "ADX"), ("zdx", "ZDX"), ("tlx", "TLX"), ("integra", "Integra"),
        ("nsx", "NSX"), ("ilx", "ILX"), ("rlx", "RLX"), ("tl", "TL"), ("tsx", "TSX"),
    ],
}
