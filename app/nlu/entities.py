"""Entity / slot extraction for English, Bahasa Malaysia and Manglish budgeting messages.

Slots: amount (RM), category, date, merchant, description.
Default backend = regex + bilingual lexicon (deterministic, fast, testable, works offline).
An optional GLiNER zero-shot backend (extract_gliner) can be compared in scripts/evaluate.py.

Spoken numbers ("fifteen ringgit", "lima belas ringgit") are converted too, because voice input
arrives as words, not digits.
"""
import re
from datetime import date, timedelta

CATEGORY_LEXICON = {
    "food": "lunch dinner breakfast supper makan makanan minuman nasi mamak kopi coffee teh tea food ayam minum snack air "
            "roti canai mee bihun kfc mcd mcdonald mcdonalds starbucks restoran kedai kantin cafe kafe sarapan "
            "tapau bubble boba grocery groceries barang dapur milo burger pizza tealive zus speedmart mydin pasaraya lemak goreng laksa satay sate ckt kuey teow teh tarik cendol ais kopitiam brunch dessert kuih sup lauk ikan telur sayur tomyam grabfood foodpanda shopeefood mekdi kopi lunch minum makan malam tengahari sarapan nasi",
    "transport": "grab bus bas petrol minyak lrt mrt parking tol ktm transport pengangkutan teksi taxi tambang train "
                 "komuter ride bolt mycar fuel petronas motor motosikal ehailing e-hailing kereta rapidkl rapid flight tiket tiket-bas ets tambang kapcai servis tayar",
    "study": "book books buku print printing photostat stationery alat tulis pen kertas assignment "
             "kursus course exam peperiksaan lab tuition tuisyen pelajaran projek yuran bookstore kedai buku fee fees nota notes textbook kalkulator calculator folder fail",
    "utilities": "bil elektrik electric electricity tnb wifi internet topup top-up prepaid phone telefon credit utility utilities unifi data syabas reload topup",
    "entertainment": "movie wayang game games netflix spotify konsert concert cinema tgv gsc karaoke "
                     "hiburan outing hangout youtube disney steam roblox mlbb diamond pubg genshin bowling arcade tengok main-game valorant topup-game",
    "shopping": "shopping baju shirt shoes kasut shopee lazada tudung beg bag clothes pakaian skincare mall tiktok laptop hoodie jacket mekap makeup make-up foundation concealer lipstik lipstick bedak maskara mascara blusher perfume minyak-wangi sabun syampu shampoo kosmetik cosmetic eyeliner serum moisturizer sunscreen sneakers seluar dress baju-kurung handbag earphone casing charger aksesori accessories shein uniqlo zalora sephora kain hoodie jeans",
    "health": "ubat clinic klinik farmasi pharmacy doctor doktor hospital vitamin gigi dental watsons guardian gym panadol dentist gigi cermin ubat-batuk spec plaster supplement",
    "rent": "sewa rent rumah hostel asrama deposit kolej",
    "saving": "simpan save saved saving savings tabung asb",
}
_CAT_PATTERNS = {
    cat: [re.compile(rf"(?<![a-z]){re.escape(w)}(?![a-z])") for w in words.split()]
    for cat, words in CATEGORY_LEXICON.items()
}

# merchant lexicon: lowercase key -> (display name, default category)
MERCHANTS = {
    "kfc": ("KFC", "food"), "mcd": ("McDonald's", "food"), "mcdonald's": ("McDonald's", "food"), "mcdonalds": ("McDonald's", "food"),
    "starbucks": ("Starbucks", "food"), "zus": ("ZUS Coffee", "food"), "tealive": ("Tealive", "food"), "mamak": ("Mamak", "food"),
    "99 speedmart": ("99 Speedmart", "food"), "speedmart": ("99 Speedmart", "food"), "mydin": ("Mydin", "food"), "tesco": ("Tesco", "food"),
    "lotus": ("Lotus's", "food"), "aeon": ("AEON", "shopping"), "giant": ("Giant", "food"), "kantin": ("Kantin", "food"),
    "grab": ("Grab", "transport"), "bolt": ("Bolt", "transport"), "petronas": ("Petronas", "transport"), "shell": ("Shell", "transport"),
    "ktm": ("KTM", "transport"), "lrt": ("LRT", "transport"), "mrt": ("MRT", "transport"),
    "shopee": ("Shopee", "shopping"), "lazada": ("Lazada", "shopping"), "tiktok shop": ("TikTok Shop", "shopping"),
    "watsons": ("Watsons", "health"), "guardian": ("Guardian", "health"),
    "popular": ("Popular", "study"), "netflix": ("Netflix", "entertainment"), "spotify": ("Spotify", "entertainment"),
    "tgv": ("TGV", "entertainment"), "gsc": ("GSC", "entertainment"), "unifi": ("Unifi", "utilities"), "maxis": ("Maxis", "utilities"),
    "celcom": ("Celcom", "utilities"), "digi": ("Digi", "utilities"), "tnb": ("TNB", "utilities"),
    "touch n go": ("Touch 'n Go", "transport"), "touch 'n go": ("Touch 'n Go", "transport"), "tng": ("Touch 'n Go", "transport"),
}
_MERCH_PATTERNS = [(re.compile(rf"(?<![a-z0-9']){re.escape(k)}(?![a-z0-9'])"), v) for k, v in sorted(MERCHANTS.items(), key=lambda kv: -len(kv[0]))]
_AT_PLACE = re.compile(r"\b(?:at|kat|di|dekat|from|dari)\s+((?:[A-Z][\w'&.-]*)(?:\s+[A-Z][\w'&.-]*){0,3})")

_NUM = r"(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
_RM_PREFIX = re.compile(rf"(?:rm|myr)\s*{_NUM}(?:\s*(k)\b)?", re.I)
_UNIT_SUFFIX = re.compile(rf"{_NUM}\s*(?:ringgit|rm|bucks|hengget|ringgit malaysia)\b", re.I)
_SEN = re.compile(r"\b(\d{1,3})\s*sen\b", re.I)
_BARE = re.compile(rf"(?<![\d.:/-]){_NUM}(?![\d:/-])")

MONTHS = {
    "jan": 1, "january": 1, "januari": 1, "feb": 2, "february": 2, "februari": 2, "mar": 3, "march": 3,
    "mac": 3, "apr": 4, "april": 4, "may": 5, "mei": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "julai": 7, "aug": 8, "august": 8, "ogos": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "okt": 10, "oktober": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
    "dis": 12, "disember": 12,
}
_DATE_DM = re.compile(r"\b(\d{1,2})\s*(?:hb\.?|th|st|nd|rd)?\s*(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b", re.I)
_DATE_SLASH = re.compile(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b")

# ------------------------------------------------------------------ spoken numbers
_EN_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                       "fifteen sixteen seventeen eighteen nineteen".split())}
_EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_BM_UNITS = {"kosong": 0, "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7, "lapan": 8, "sembilan": 9,
             "sepuluh": 10, "sebelas": 11}
_BM_SPECIAL = {"seratus": 100, "seribu": 1000}
_NUMWORDS = set(_EN_UNITS) | set(_EN_TENS) | set(_BM_UNITS) | set(_BM_SPECIAL) | {"hundred", "thousand", "belas", "puluh", "ratus", "ribu"}
_MONEY_UNITS = {"ringgit", "rm", "bucks", "hengget", "dollars", "myr"}


def _eval_number_words(tokens):
    total = cur = last = 0
    for t in tokens:
        if t in _EN_UNITS or t in _BM_UNITS:
            v = _EN_UNITS.get(t, _BM_UNITS.get(t))
            cur += v
            last = v
        elif t in _EN_TENS:
            cur += _EN_TENS[t]; last = 0
        elif t in _BM_SPECIAL:
            if t == "seribu":
                total += 1000
            else:
                cur += 100
            last = 0
        elif t == "hundred":
            cur = (cur or 1) * 100; last = 0
        elif t == "thousand":
            total += (cur or 1) * 1000; cur = 0; last = 0
        elif t == "belas":
            cur += 10; last = 0
        elif t == "puluh":
            cur += last * 9; last = 0      # 'dua puluh': 2 -> 20
        elif t == "ratus":
            cur += last * 99; last = 0     # 'dua ratus': 2 -> 200
        elif t == "ribu":
            total += (cur or 1) * 1000; cur = 0; last = 0
    return total + cur


def parse_spoken_amount(text: str):
    """'fifteen ringgit', 'twenty five ringgit', 'rm lima belas', 'seratus ringgit' -> number (or None)."""
    toks = re.findall(r"[a-z']+", text.lower())
    i = 0
    while i < len(toks):
        if toks[i] in _NUMWORDS:
            j = i
            while j < len(toks) and (toks[j] in _NUMWORDS or (toks[j] in ("and", "dan") and j + 1 < len(toks) and toks[j + 1] in _NUMWORDS)):
                j += 1
            seq = [t for t in toks[i:j] if t not in ("and", "dan")]
            after_ok = j < len(toks) and toks[j] in _MONEY_UNITS
            before_ok = i > 0 and toks[i - 1] in ("rm", "myr")
            if (after_ok or before_ok) and seq:
                v = _eval_number_words(seq)
                if v > 0:
                    return float(v)
            i = j
        else:
            i += 1
    return None


def _to_float(s: str) -> float:
    return float(s.replace(",", ""))


def parse_amount(text: str):
    """First money amount: 'rm12.50', '12 ringgit', '1,200', 'rm2k', '50 sen', or spoken 'fifteen ringgit'."""
    t = text.lower()
    m = re.search(r"\b(?:rm|myr)\s*(\d{1,4})\s+(\d{2})\b(?!\s*(?:bulan|months?|minggu|weeks?|hari|days?|kali|times?|orang|org|friends?|kawan|%))", t)
    if m:  # spoken-style decimal: 'rm 3 50' = RM3.50
        return float(f"{m.group(1)}.{m.group(2)}")
    m = _RM_PREFIX.search(t)
    if m:
        v = _to_float(m.group(1))
        return v * 1000 if m.group(2) else v
    m = _UNIT_SUFFIX.search(t)
    if m:
        return _to_float(m.group(1))
    spoken = parse_spoken_amount(t)
    if spoken is not None:
        return spoken
    m = _SEN.search(t)
    if m:
        return round(int(m.group(1)) / 100, 2)
    t2 = _DATE_DM.sub(" ", t)
    t2 = re.sub(r"\b\d+\s*(?:bulan|months?|minggu|weeks?|hari|days?|kali|times?|x|orang|friends?|kawan|%|percent|peratus)\b", " ", t2)
    m = _BARE.search(t2)
    if m:
        return _to_float(m.group(1))
    return None


def parse_merchant(text: str):
    """Known Malaysian merchant (lexicon) or a capitalised place after 'at/kat/di/from'. Returns display name or None."""
    low = text.lower()
    for pat, (name, _) in _MERCH_PATTERNS:
        if pat.search(low):
            return name
    m = _AT_PLACE.search(text)
    if m:
        cand = m.group(1).strip()
        if cand.lower() not in ("rm", "myr"):
            return cand[:40]
    return None


def merchant_category(merchant: str):
    if not merchant:
        return None
    for k, (name, cat) in MERCHANTS.items():
        if name.lower() == merchant.lower():
            return cat
    return None


def parse_category(text: str):
    t = text.lower()
    if re.search(r"minyak\s+wangi|\bperfume\b", t):
        return "shopping"
    if re.search(r"(?:top\s*-?up|reload)\s+(?:game|mlbb|steam|roblox|diamond)|\b(?:mlbb|roblox|pubg|genshin|valorant)\b", t):
        return "entertainment"
    if re.search(r"\b(bil|bill)\s+air\b|\bwater\s+bill\b", t):
        return "utilities"
    if re.search(r"\bgrab\b|touch\s*'?n'?\s*go|\btng\b", t):   # e-wallet top-up for tolls/transport, not phone credit
        return "transport"
    best, best_hits = None, 0
    for cat, pats in _CAT_PATTERNS.items():
        hits = sum(1 for p in pats if p.search(t))
        if hits > best_hits:
            best, best_hits = cat, hits
    if best is None:
        # fall back to a known merchant's usual category ('shopee ...' -> shopping)
        return merchant_category(parse_merchant(text))
    return best


def parse_date(text: str, today: date):
    """Relative words (today/yesterday/semalam/kelmarin/tadi) -> date. Default today."""
    t = text.lower()
    if re.search(r"\b(kelmarin|day before yesterday)\b", t):
        return today - timedelta(days=2)
    if re.search(r"\b(yesterday|semalam|last night|malam tadi)\b", t):
        return today - timedelta(days=1)
    m = re.search(r"\b(\d+)\s*(?:days? ago|hari lepas|hari lalu)\b", t)
    if m:
        return today - timedelta(days=int(m.group(1)))
    return today


def parse_future_date(text: str, today: date):
    """Date for reminders: '15 dec', '15 disember', '25/12', 'tomorrow', 'esok', 'next week'."""
    t = text.lower()
    if re.search(r"\b(tomorrow|esok)\b", t):
        return today + timedelta(days=1)
    if re.search(r"\b(lusa)\b", t):
        return today + timedelta(days=2)
    if re.search(r"\b(next week|minggu depan)\b", t):
        return today + timedelta(days=7)
    m = _DATE_DM.search(t)
    if m:
        d, mon = int(m.group(1)), MONTHS[m.group(2).lower()]
        return _safe_future(today, mon, d)
    m = _DATE_SLASH.search(t)
    if m:
        d, mon = int(m.group(1)), int(m.group(2))
        if 1 <= mon <= 12 and 1 <= d <= 31:
            return _safe_future(today, mon, d)
    return None


def _safe_future(today: date, month: int, day: int):
    for yr in (today.year, today.year + 1):
        try:
            cand = date(yr, month, day)
        except ValueError:
            return None
        if cand >= today:
            return cand
    return None


def parse_period(text: str):
    t = text.lower()
    if re.search(r"\b(week|weekly|minggu|mingguan)\b", t):
        return "week"
    if re.search(r"\b(today|hari ini|harini)\b", t):
        return "today"
    return "month"


def parse_months(text: str):
    m = re.search(r"(\d+)\s*(?:bulan|months?)\b", text.lower())
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*(?:tahun|years?|yrs?)\b", text.lower())
    if m:
        return int(m.group(1)) * 12
    return None


def parse_goal_name(text: str):
    m = re.search(r"\b(?:for|untuk|utk|buat|nak beli|to buy|beli)\s+(?:a |an |satu |sebuah |my |the )?([a-z ]{2,30}?)(?:\s+(?:in|within|dalam|by|sebelum)\b|\s+\d|$|[.,!?])", text.lower())
    return m.group(1).strip() if m else None


def parse_people(text: str):
    t = text.lower()
    m = re.search(r"(\d+)\s*(?:friends?|kawan|kwn|orang|org|ppl|people|pax|others|lagi)\b", t)
    if m:
        return int(m.group(1))
    m = re.search(r"(?:between|among|antara)\s+(\d+)", t)
    if m:
        return int(m.group(1)) - 1
    m = re.search(r"\b(?:split|bahagi|bahagikan)\s+(\d+)\b(?!\s*(?:rm|ringgit))", t)   # 'split 4 la' = 4 people in total
    if m and int(m.group(1)) >= 2:
        return int(m.group(1)) - 1
    m = re.search(r"\b(?:with|dengan|dgn|dgnn|ngan)\s+(\d+)\b", t)
    if m:
        return int(m.group(1))
    return None


def parse_percent(text: str):
    m = re.search(r"(\d{1,3})\s*(?:%|percent|peratus)", text.lower())
    return int(m.group(1)) if m else None


def parse_times_per_week(text: str):
    m = re.search(r"(\d+)\s*(?:kali|times?|x)\s*(?:a|per|seminggu|sminggu|one)?\s*(?:week|minggu)?", text.lower())
    return int(m.group(1)) if m else None


def extract_all(text: str, today: date):
    """Slot dictionary used by the chatbot and by the evaluation script."""
    merchant = parse_merchant(text)
    return {
        "amount": parse_amount(text),
        "category": parse_category(text),
        "date": parse_date(text, today).isoformat(),
        "merchant": merchant,
        "period": parse_period(text),
    }


def extract_gliner(text: str, model=None):
    """Optional zero-shot NER backend (`pip install gliner`, needs internet on first run).
    Returns a dict with amount/category/merchant keys, or None when GLiNER is not installed."""
    try:
        from gliner import GLiNER  # type: ignore
    except Exception:
        return None
    model = model or GLiNER.from_pretrained("urchade/gliner_multi-v2.1")
    ents = model.predict_entities(text, ["money amount", "expense category", "merchant"], threshold=0.4)
    out = {"amount": None, "category": None, "merchant": None}
    for e in ents:
        if e["label"] == "money amount" and out["amount"] is None:
            out["amount"] = parse_amount(e["text"])
        elif e["label"] == "expense category" and out["category"] is None:
            out["category"] = parse_category(e["text"])
        elif e["label"] == "merchant" and out["merchant"] is None:
            out["merchant"] = e["text"]
    return out
