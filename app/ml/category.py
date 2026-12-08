"""Feature 1 - learned expense categoriser (char n-gram TF-IDF + Logistic Regression).

Why: the keyword lexicon only knows words someone typed in. Character n-grams generalise to typos, rojak spellings and
unseen foods ('nasik lemak', 'bubur ayam', 'tapau mamak'). The user's own confirmed history is mixed in with a higher
weight, so the model personalises as they correct it. Order of trust at prediction time:
   1. merchant the user corrected before  ->  2. keyword rules  ->  3. this model (only if probability >= MIN_PROB)."""
import random
import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

from app.nlu import entities, slang

MIN_PROB = 0.7   # chosen on the gold set: nonsense text scores up to ~0.64, real expense phrases clear 0.7 at 94% coverage
CATS = ["food", "transport", "study", "utilities", "entertainment", "shopping", "health", "rent"]

# Hand-written extra vocabulary (developer-written, not real user logs): words the lexicon does not contain.
EXTRA = {
    "food": "nasik lemak|bubur ayam|mee goreng mamak|roti canai|teh tarik|kopi o|char kuey teow|ayam penyet|nasi kandar|burger bakar|mi kari|laksa|tosai|"
            "tapau mamak|sarapan kantin|makan tengah hari|dinner dengan geng|cendol|ais kacang|sushi king|secret recipe|old town|boba|kopitiam|roti bakar|"
            "air tebu|kuih|keropok|maggi cup|snek|belanja kawan makan|makan luar|lauk|sup tulang|western food|nasi ayam|pau|dim sum|bufet ramadan|bazar ramadan",
    "transport": "tambang bas|tambang lrt|touch n go reload|tol|parking kampus|isi minyak|minyak motor|grab ke kolej|bolt balik rumah|ktm komuter|ticket bas balik kampung|"
                 "tiket bas|teksi|e-hailing|duit minyak kereta|servis motor|tayar motor|saman parking|rapid kl|bas shuttle|tambang ke kl|flight balik|tiket kapal terbang|moto tukar minyak",
    "study": "photostat nota|print assignment|beli buku teks|yuran kursus|alat tulis|pen dan kertas|binding report|poster fyp|kalkulator saintifik|buku latihan|"
             "langganan chatgpt|yuran exam|nota kuliah|laminate|cetak poster|usb pendrive untuk tugasan|bayar sijil|buku rujukan|kertas A4|folder fail|projek capstone",
    "utilities": "bil api|bil air|bil internet|top up prepaid|topup digi|reload celcom|wifi rumah sewa|bayar unifi|bil elektrik bulan ni|data plan|maxis postpaid|sewa router|gas dapur|tukar tong gas",
    "entertainment": "tengok wayang|tiket konsert|langganan netflix|spotify premium|topup mlbb|beli skin game|karaoke|bowling|escape room|cuti jalan jalan|tiket tgv|"
                     "gsc movie|arked game|steam sale|disney plus|youtube premium|main snooker|futsal sewa court|tiket theme park|genting trip",
    "shopping": "beli baju raya|tudung baru|kasut sukan|beg sandang|shopee haul|lazada order|baju t shirt|seluar jeans|minyak wangi|make up|lipstik|moisturiser|"
                "skincare|barang dapur|beli telefon casing|headphone|hadiah birthday kawan|kedai runcit|mydin|giant|aeon|jam tangan|cermin mata|alat solek",
    "health": "beli ubat batuk|jumpa doktor|klinik kampus|panadol|vitamin c|ubat demam|ubat gigi cabut|pergi dentist|cermin mata klinik|ujian darah|plaster ubat|inhaler|gym membership|protein shake|farmasi guardian",
    "rent": "bayar sewa bilik|sewa rumah bulan ni|deposit rumah|yuran asrama|yuran kolej kediaman|sewa hostel|duit sewa|bayar landlord|bayar sewa|deposit bilik",
}
_TMPL = ["{x}", "{x} rm{a}", "belanja {x}", "{x} tadi", "beli {x}", "spent on {x}", "{x} kt kedai", "bayar {x}", "{x} semalam rm{a}", "{x} {a} ringgit"]


def _typo(s, r):
    if len(s) < 5 or r.random() > 0.5:
        return s
    i = r.randrange(1, len(s) - 1)
    return s[:i] + s[i + 1:] if r.random() < 0.5 else s[:i] + s[i + 1] + s[i] + s[i + 2:]


def training_data(seed=11):
    r = random.Random(seed)
    X, y = [], []
    for cat, words in entities.CATEGORY_LEXICON.items():
        if cat not in CATS:
            continue
        for w in words.split():
            for t in r.sample(_TMPL, 3):
                X.append(t.format(x=w, a=r.choice([3, 5, 8, 12, 20, 45]))); y.append(cat)
    for cat, phrases in EXTRA.items():
        for p in phrases.split("|"):
            for t in r.sample(_TMPL, 4):
                s = t.format(x=p, a=r.choice([3, 5, 8, 12, 20, 45]))
                X.append(s); y.append(cat)
                X.append(_typo(s, r)); y.append(cat)
    for m, (_, cat) in entities.MERCHANTS.items():
        if cat in CATS:
            X.append(f"{m} rm{r.choice([5, 9, 15, 30])}"); y.append(cat)
    return X, y


def prep(text):
    t = slang.normalize(text.lower())
    return re.sub(r"(?:rm|myr)?\s*\d+(?:[.,]\d+)?\s*(?:ringgit|rm)?", " ", t).strip()


def make_pipeline_model():
    return make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=1),
                         LogisticRegression(C=12, max_iter=2000))


class CategoryModel:
    def __init__(self):
        X, y = training_data()
        self.pipe = make_pipeline_model().fit([prep(t) for t in X], y)

    def predict(self, text):
        p = self.pipe.predict_proba([prep(text)])[0]
        i = int(np.argmax(p))
        return self.pipe.classes_[i], float(p[i])

    def personalised(self, rows, weight=3):
        """rows = [(description, category)] confirmed by this user. Returns a model that also learned from them."""
        X, y = training_data()
        extra = [(prep(d), c) for d, c in rows if d and c in CATS]
        if len(extra) < 10:
            return self
        m = make_pipeline_model()
        m.fit([prep(t) for t in X] + [d for d, _ in extra] * weight, y + [c for _, c in extra] * weight)
        out = CategoryModel.__new__(CategoryModel)
        out.pipe = m
        return out


_M = None


def model():
    global _M
    if _M is None:
        _M = CategoryModel()
    return _M


def suggest(text, c=None, uid=None):
    """-> {'category','confidence','source'} or None. Never raises."""
    try:
        if c is not None and uid is not None:
            from app.services import ledger
            m = entities.parse_merchant(text)
            rec = ledger.recall_category(c, uid, m) if m else None
            if rec:
                return {"category": rec, "confidence": 0.99, "source": "user_history"}
        cat = entities.parse_category(text)
        if cat:
            return {"category": cat, "confidence": 0.9, "source": "rules"}
        mdl = model()
        if c is not None and uid is not None:
            rows = [(r["description"] or r["merchant"] or "", r["category"]) for r in c.execute(
                "SELECT description, merchant, category FROM transactions WHERE user_id=? AND category IN (%s) ORDER BY id DESC LIMIT 300" % ",".join("?" * len(CATS)),
                (uid, *CATS)).fetchall()]
            mdl = mdl.personalised(rows)
        cat, p = mdl.predict(text)
        return {"category": str(cat), "confidence": round(p, 3), "source": "ml"} if p >= MIN_PROB else None
    except Exception:
        return None
