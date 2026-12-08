"""Synthetic labelled-utterance generator (English / BM / Manglish).

The proposal says conversational data must be created separately from the Kaggle financial
datasets. This builds the TRAINING set from templates. The held-out TEST set lives in
tests/test_utterances.py and is hand-written with different wording, so evaluation is not
just the model re-reading its own templates.
"""
import random

AMOUNTS = ["5", "8", "12", "3.50", "15", "20", "7.50", "25", "40", "60", "100", "250", "500", "1200", "18", "9", "30"]
FOODS = ["lunch", "dinner", "breakfast", "nasi lemak", "makan mamak", "kopi", "teh tarik", "makan", "ayam goreng", "nasi ayam",
         "bubble tea", "roti canai", "snack", "mcd", "kfc", "sarapan", "tealive", "zus coffee"]
TRANSPORT = ["grab", "bus", "petrol", "lrt", "parking", "tol", "minyak", "ktm", "bolt"]
STUDY = ["books", "buku", "printing", "photostat", "stationery", "course fee", "lab manual", "belanja assignment", "alat tulis"]
UTIL = ["wifi", "bil elektrik", "topup", "prepaid", "internet", "phone bill", "top up"]
ENT = ["movie", "wayang", "netflix", "spotify", "game", "karaoke", "concert"]
SHOP = ["baju", "shoes", "shopee", "lazada", "tudung", "skincare", "clothes"]
HEALTH = ["ubat", "clinic", "klinik", "farmasi", "vitamin"]
RENT = ["duit sewa", "sewa bilik", "yuran kolej", "hostel fee"]
ALL_ITEMS = FOODS + TRANSPORT + STUDY + UTIL + ENT + SHOP + HEALTH + RENT
CATS = ["food", "transport", "study", "utilities", "entertainment", "shopping", "health", "makanan", "bil"]
WHEN = ["", "", "", " today", " just now", " yesterday", " semalam", " tadi", " hari ini"]
MONEY_FMT = ["RM{a}", "rm{a}", "RM {a}", "{a} ringgit", "{a}rm", "{a}"]
PEOPLE = ["2", "3", "4", "5"]
GOAL_ITEMS = ["laptop", "phone", "trip", "umrah", "motor", "tablet", "emergency fund", "camera"]


def _m(r, a=None):
    return r.choice(MONEY_FMT).format(a=a or r.choice(AMOUNTS))


T = {
    "add_expense": [
        "spent {m} on {i}{w}", "i spent {m} on {i}{w}", "paid {m} for {i}{w}", "bought {i} {m}{w}",
        "{i} {m}{w}", "{i} cost {m}", "just paid {m} for {i}", "log expense {m} {i}", "add expense {m} for {i}",
        "belanja {m} untuk {i}{w}", "bayar {i} {m}{w}", "beli {i} {m}{w}", "habis {m} untuk {i}{w}",
        "tadi {i} {m}", "dah bayar {i} {m}", "{w2}{i} je {m}", "aku spend {m} kat {i}{w}",
        "tadi makan {i} kena {m}", "catat belanja {m} {i}", "kena bayar {m} untuk {i}", "{m} {i}",
        "spend {m} for {i} la{w}", "baru beli {i} dalam {m}", "{i} ni {m} jer",
        "i spent {m} on {i}.", "tadi bayar {i} {m}.", "saya belanja {m} untuk {i}", "tadi {i} {m} kat mydin", "bayar {i} {m} guna duit elaun",
        "i bought {i}{w}", "just bought {i}", "spent money on {i}{w}", "i paid for {i}", "ate {i}{w}", "had {i}{w}",
        "aku beli {i}{w}", "tadi beli {i}", "baru bayar {i}", "belanja {i}{w}", "dah beli {i}", "tadi makan {i}",
    ],
    "add_income": [
        "received {m} allowance", "got {m} from my parents", "my allowance came in {m}", "ptptn masuk {m}",
        "add income {m}", "received {m} salary from part time", "got paid {m} today", "i earned {m} from tutoring",
        "dapat {m} dari mak", "duit allowance masuk {m}", "terima gaji part time {m}", "biasiswa masuk {m}",
        "saya dapat elaun {m}", "elaun masuk {m} hari ni", "dapat elaun {m}", "terima elaun {m} dari ibu bapa", "my elaun {m} came in",
        "mak bagi {m}", "dapat duit {m} hari ini", "income {m} dari kerja part time", "ptptn dah masuk {m} yeay",
        "my scholarship {m} just arrived", "abah transfer {m}", "dapat upah {m}", "gaji masuk {m}",
    ],
    "set_limit": [
        "set my {c} limit to {m}", "limit {c} {m} a month", "set budget {m} for {c}", "i want to spend max {m} on {c}",
        "set monthly limit {m}", "cap my {c} at {m}", "my total budget is {m} this month",
        "letak had {c} {m}", "set had belanja {c} {m} sebulan", "bajet {c} {m}", "had bulanan {m}",
        "nak limit {c} dekat {m}", "tetapkan bajet bulanan {m}", "tak nak belanja lebih {m} untuk {c}",
        "budget {c} {m} je", "change {c} limit to {m}",
    ],
    "check_balance": [
        "how much do i have left", "what is my balance", "remaining budget?", "how much money is left this month",
        "can i still spend on {c}", "how much left for {c}", "check balance", "balance left",
        "berapa baki duit saya?", "berapa baki duit aku", "baki duit lagi berapa", "tinggal berapa lagi", "duit aku lagi berapa",
        "berapa lagi boleh belanja {c}", "baki bajet {c}", "ada lagi duit tak", "baki minggu ni berapa",
        "how much can i spend today", "boleh belanja berapa hari ni", "wallet left how much", "check baki",
    ],
    "summary": [
        "show my spending summary", "weekly summary please", "how much did i spend this month",
        "monthly report", "where did my money go", "spending breakdown", "total expenses this week",
        "summary minggu ni", "laporan belanja bulan ni", "berapa aku dah belanja", "duit aku pergi mana",
        "ringkasan perbelanjaan", "tengok summary bulan ni", "jumlah belanja minggu ni", "show my expenses",
        "list my recent spending", "category breakdown", "belanja paling banyak kat mana",
    ],
    "advice": [
        "give me saving tips", "how can i save more", "any advice for my spending", "am i spending too much",
        "tips jimat duit", "macam mana nak jimat", "ada tips tak", "aku boros ke", "nasihat untuk bajet aku",
        "how do i spend less on food", "help me cut costs", "nak jimat belanja makan macam mana",
        "advice on my budget", "bagi cadangan jimat", "is my spending healthy", "rate my spending habits",
        "how should i manage my money", "teach me to manage money", "bagi nasihat urus duit", "macam mana nak urus duit",
        "help me plan my money", "tolong nasihat kewangan aku", "how do i budget better", "ada nasihat pasal bajet tak",
    ],
    "forecast": [
        "will my money last until the end of the month", "predict my spending", "forecast my balance",
        "how many days will my money last", "will i run out of money", "end of month projection",
        "duit aku cukup tak sampai hujung bulan", "boleh tahan ke duit ni", "ramal belanja aku",
        "berapa hari lagi duit aku boleh bertahan", "aku akan kehabisan duit ke", "cukup tak duit ni",
        "projection for this month", "when will i run out of cash", "sampai bila duit ni cukup",
    ],
    "set_goal": [
        "i want to save {m} for a {g} in {n} months", "save {m} for {g} within {n} months",
        "goal {m} for {g}", "set a saving goal {m} {g}", "i want to buy a {g} cost {m} in {n} months",
        "nak simpan {m} untuk {g} dalam {n} bulan", "target simpan {m} untuk {g}", "nak beli {g} {m} dalam {n} bulan",
        "saving goal {g} {m}", "buat goal simpanan {m} untuk {g}", "aku nak kumpul {m} buat {g}",
        "help me save for a {g} {m} in {n} months",
    ],
    "what_if": [
        "what if i cut {c} by {p}%", "what if i spend {t} times less on {c} per week",
        "how much can i save if i reduce {c} by {p} percent", "if i skip {c} {t} times a week how much do i save",
        "kalau aku kurangkan {c} {p}% berapa jimat", "kalau kurang makan luar {t} kali seminggu berapa jimat",
        "what if i reduce {c} spending", "simulate cutting {c} {p}%", "bagaimana kalau aku potong {c} {p} peratus",
        "kalau tak beli {c} {t} kali seminggu", "if i stop {c} {t}x a week",
    ],
    "split_bill": [
        "split {m} with {n} friends", "split bill {m} between {n}", "divide {m} among {n} people",
        "bagi bil {m} dengan {n} kawan", "split {m} dengan {n} orang", "kongsi bayar {m} {n} orang",
        "we are {n} people bill {m} how much each", "bill {m} for {n} of us per person",
        "kita {n} orang bil {m} seorang berapa", "bahagi {m} {n} orang",
    ],
    "find_food": [
        "where can i eat cheap near campus", "cheap food near me", "suggest a place to eat under {m}",
        "cadang tempat makan murah", "nak makan murah kat mana", "tempat makan dekat kampus",
        "any budget meal nearby", "recommend cheap lunch spot", "makan apa dengan baki aku hari ni",
        "kedai makan murah area sini", "where to eat with my budget today", "cari kedai makan jimat",
    ],
    "aid_help": [
        "i have no money left need help", "where can i get financial aid", "i need financial assistance",
        "any scholarship or bantuan for students", "duit dah habis tolong", "mana nak mohon bantuan kewangan",
        "ada bantuan pelajar tak", "i am struggling financially", "aku susah duit tak cukup nak makan",
        "emergency fund help for students", "bantuan zakat pelajar", "need urgent money help",
    ],
    "reminder": [
        "remind me to pay {x} on {d}", "set reminder for {x} {d}", "ingatkan aku bayar {x} pada {d}",
        "reminder {x} {d}", "tolong ingatkan {x} {d}", "remind me about {x} tomorrow", "jangan lupa bayar {x} {d}",
        "ingatkan bayar {x} esok", "add reminder {x} on {d}", "remind me {x} next week",
    ],
    "history": [
        "show my recent transactions", "list my last expenses", "what did i buy this week", "transaction history",
        "show my {c} expenses", "history for {c}", "what did i spend on yesterday", "recent purchases",
        "tunjuk transaksi terbaru", "senarai belanja aku", "apa aku beli semalam", "sejarah perbelanjaan",
        "tunjuk belanja {c} aku", "belanja terakhir aku apa", "list expenses this week",
    ],
    "afford_check": [
        "can i afford to spend {m} today", "can i afford {m}", "is it ok to spend {m} on {i}", "can i buy {i} for {m}",
        "should i spend {m} on {i}", "am i able to afford {m} today", "can i still spend {m}",
        "boleh ke aku belanja {m} hari ni", "mampu tak aku beli {i} {m}", "boleh tak saya belanja {m} hari ini",
        "cukup tak duit untuk {i} {m}", "boleh beli {i} {m} ke", "is {m} for {i} within my limit",
    ],
    "safe_daily": [
        "how much can i spend per day until my next allowance", "what is my daily spending limit", "safe daily budget",
        "daily burn rate", "how much per day until next allowance", "how many days until my next allowance",
        "berapa banyak duit saya boleh guna sampai elaun seterusnya", "berapa boleh belanja sehari", "had belanja harian saya berapa",
        "bila elaun seterusnya masuk", "berapa hari lagi sampai elaun", "limit belanja harian berapa", "safe to spend today how much",
    ],
    "reduce_spending": [
        "i want to reduce my {c} spending", "saya nak kurangkan perbelanjaan {c}", "how can i spend less on {c}",
        "nak jimat belanja {c}", "help me cut down {c} expenses", "kurangkan belanja {c}", "i spend too much on {c}",
        "saya nak kurangkan belanja {c}", "want to cut {c} costs", "tolong kurangkan perbelanjaan {c} saya", "how to reduce {c} expenses",
    ],
    "undo": [
        "undo", "delete last transaction", "remove the last expense", "cancel that", "padam yang terakhir",
        "salah, buang tadi", "undo last entry", "batal transaksi tadi", "wrong entry delete it", "buang entry terakhir",
    ],
    "greet": [
        "hi", "hello", "hey", "good morning", "assalamualaikum", "hai", "helo", "selamat pagi", "yo", "hi there",
        "morning", "salam", "hello bot", "hai bot",
    ],
    "help": [
        "help", "what can you do", "how to use this", "menu", "tolong", "apa awak boleh buat", "macam mana nak guna",
        "show commands", "what can i ask you", "bantuan",
    ],
    "faq": [
        "what is a budget", "how does the 50/30/20 rule work", "what is an emergency fund", "difference between needs and wants",
        "why should i track expenses", "what is compound interest", "apa itu bajet", "kenapa perlu simpan duit",
        "apa itu dana kecemasan", "macam mana nak mula menabung", "what is inflation", "how to avoid impulse buying",
        "how to deal with peer pressure spending", "macam mana nak elak boros", "what is a credit card", "apa beza keperluan dan kehendak",
        "is it good to use buy now pay later", "how much should i save every month",
    ],
    "out_of_scope": [
        "what is the weather today", "tell me a joke", "who won the football match", "play some music",
        "what time is it in london", "cuaca hari ini macam mana", "ceritakan jenaka", "siapa menang bola semalam",
        "translate this to french", "how tall is mount everest", "write me a poem", "what is the capital of japan",
        "kereta apa yang best", "recommend a movie", "how to cook rice", "resepi nasi goreng", "asdfgh", "blah blah",
        "can you do my homework", "who is the prime minister",
    ],
}


def manglish_oos(path=None):
    """80 real, non-money Manglish social-media sentences as out_of_scope examples (data/manglish_oos.csv; source: Malaysian
    Manglish NLP Dataset, MIT). Cuts false triggers on casual chat; see reports/manglish_eval.md."""
    import csv
    from pathlib import Path
    p = Path(path) if path else Path(__file__).resolve().parent.parent.parent / "data" / "manglish_oos.csv"
    X = []
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            X = [(r.get("text") or "").strip() for r in csv.DictReader(f)]
    X = [t for t in X if t]
    return X, ["out_of_scope"] * len(X)


def general_oos(path=None):
    """85 general-knowledge questions (coding, science, sports, travel...) as out_of_scope examples (data/general_oos.csv).
    Source: the ChatGPT-Style 1M Conversation Dataset (Kaggle) has 13M rows but only 121 distinct user questions, so only its
    unique non-money questions are used. Source and licence still to be confirmed before citing."""
    import csv
    from pathlib import Path
    p = Path(path) if path else Path(__file__).resolve().parent.parent.parent / "data" / "general_oos.csv"
    X = []
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            X = [(r.get("text") or "").strip() for r in csv.DictReader(f)]
    X = [t for t in X if t]
    return X, ["out_of_scope"] * len(X)


def generate(per_intent=60, seed=7, informal=False, manglish=True):
    r = random.Random(seed)
    X, y = [], []
    for intent, temps in T.items():
        target = per_intent if "{" in " ".join(temps) else len(temps) * 2
        seen = set()
        tries = 0
        while len(seen) < min(target, 400) and tries < 4000:
            tries += 1
            t = r.choice(temps)
            s = t.format(
                m=_m(r), a=r.choice(AMOUNTS), i=r.choice(ALL_ITEMS), c=r.choice(CATS), w=r.choice(WHEN),
                w2=r.choice(["", "tadi ", "semalam "]), p=r.choice(["10", "15", "20", "30", "50"]),
                t=r.choice(["1", "2", "3", "4"]), n=r.choice(PEOPLE if intent == "split_bill" else ["3", "6", "12", "4", "10"]),
                g=r.choice(GOAL_ITEMS), x=r.choice(["rent", "yuran", "bil wifi", "sewa", "loan", "tuition fee", "bil air"]),
                d=r.choice(["15 dec", "1 january", "25/12", "tomorrow", "esok", "30 dis", "next week"]),
            )
            if r.random() < 0.15:
                s = s.upper() if r.random() < 0.3 else s.capitalize()
            if r.random() < 0.1:
                s += r.choice([" pls", " thanks", " la", " lah", " boss", " ok"])
            if s not in seen:
                seen.add(s)
                X.append(s)
                y.append(intent)
    if informal:
        X2, y2 = informal_variants(X, y, seed)
        X, y = X + X2, y + y2
    X3, y3 = collected()
    X4, y4 = manglish_oos() if manglish else ([], [])
    X5, y5 = general_oos() if manglish else ([], [])
    return X + X3 + X4 + X5, y + y3 + y4 + y5


_INV = {"tidak": "x", "dengan": "dgn", "untuk": "utk", "sangat": "sgt", "banyak": "byk", "belanja": "blnja", "berapa": "brp", "tolong": "tlg", "boleh": "blh",
        "makan": "mkn", "tadi": "td", "sudah": "dh", "hendak": "nk", "kawan": "kwn", "orang": "org", "minggu": "mggu", "bulan": "bln", "duit": "dwit",
        "macam": "mcm", "kenapa": "knp", "ringgit": "rm", "balance": "bal", "tomorrow": "tmrw", "please": "pls", "because": "bcs", "friend": "fwend"}
_TAIL = [" la", " lah", " kot", " eh", " bro", " weh", " pls", " sis"]


def _devowel(w, r):
    if len(w) < 6 or not w.isalpha():
        return w
    return w[0] + "".join(ch for ch in w[1:] if ch not in "aeiou" or r.random() < 0.3)


def informal_variants(X, y, seed=7, frac=0.6):
    """SMS / rojak style copies of training sentences (dropped vowels, abbreviations, particles). Numbers are never touched."""
    r = random.Random(seed + 1)
    ox, oy = [], []
    for t, lab in zip(X, y):
        if r.random() > frac:
            continue
        words = t.split()
        out = []
        for w in words:
            lw = w.lower()
            if lw in _INV and r.random() < 0.7:
                out.append(_INV[lw])
            elif r.random() < 0.25:
                out.append(_devowel(w, r))
            else:
                out.append(w)
        s = " ".join(out)
        if r.random() < 0.35:
            s += r.choice(_TAIL)
        if s != t:
            ox.append(s); oy.append(lab)
    return ox, oy


def collected(path=None):
    """Extra labelled sentences gathered from classmates: data/collected_utterances.csv (columns: text,intent)."""
    import csv
    from pathlib import Path
    p = Path(path) if path else Path(__file__).resolve().parent.parent.parent / "data" / "collected_utterances.csv"
    X, y = [], []
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                t, lab = (row.get("text") or "").strip(), (row.get("intent") or "").strip()
                if t and lab in T:
                    X.append(t); y.append(lab)
    return X, y


if __name__ == "__main__":
    X, y = generate()
    print(len(X), "utterances;", len(set(y)), "intents")
    for a, b in list(zip(X, y))[:5]:
        print(b, "|", a)
