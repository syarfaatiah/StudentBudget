"""Feature 4 - spending-profile clustering (K-Means on category shares + spend/income ratio).

Trained on data/external/student_spending.csv (Kaggle, fictional/synthetic) so a brand-new user can be placed in a
profile after one month. k is chosen by silhouette over 3..5. The silhouette is REPORTED: if it is low the clusters are
soft (typical for this dataset) and the UI says 'closest profile', not 'you are type X'."""
import re
from pathlib import Path

import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

CSV = Path(__file__).resolve().parent.parent.parent / "data" / "external" / "student_spending.csv"
FEATS = ["food", "transport", "study", "entertainment", "shopping", "health", "spend_ratio"]
NAMES = {"food": "Food-heavy", "transport": "Commuter", "study": "Study-focused", "entertainment": "Fun-first", "shopping": "Shopper", "health": "Health-conscious", "spend_ratio": "High-outflow"}
TIPS = {
    "food": ("Most of your money goes on food. Meal-prep or cheaper kantin days will move the needle fastest.", "Kebanyakan duit untuk makan. Masak sendiri atau makan kantin lebih kerap paling cepat menjimatkan."),
    "transport": ("Transport is your biggest slice. Monthly passes or carpooling usually beat per-ride fares.", "Pengangkutan paling besar. Pas bulanan atau tumpang kawan selalunya lebih murah."),
    "study": ("You invest a lot in study costs. Check second-hand books and library copies.", "Banyak belanja untuk kos belajar. Cuba buku terpakai dan pinjam di perpustakaan."),
    "entertainment": ("Fun comes first for you. Set a fixed monthly fun budget so it never eats into food and rent.", "Hiburan didahulukan. Tetapkan bajet hiburan bulanan supaya tak makan duit makan dan sewa."),
    "shopping": ("Shopping/personal items are your big slice. Try a 24-hour wait before non-essentials.", "Beli-belah ialah bahagian besar. Cuba tunggu 24 jam sebelum beli barang tak perlu."),
    "health": ("Health spending stands out. Check campus clinic and generic medicines before pharmacy brands.", "Belanja kesihatan menonjol. Cuba klinik kampus dan ubat generik."),
    "spend_ratio": ("You spend a high share of what comes in. Pay yourself first: move savings out on allowance day.", "Awak belanja sebahagian besar pendapatan. Asingkan simpanan pada hari elaun masuk."),
}


def _rows():
    import csv
    X = []
    with open(CSV, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            v = {k: float(r[k] or 0) for k in ("monthly_income", "financial_aid", "food", "transportation", "books_supplies", "entertainment",
                                                 "personal_care", "miscellaneous", "technology", "health_wellness")}
            cats = [v["food"], v["transportation"], v["books_supplies"], v["entertainment"], v["personal_care"] + v["miscellaneous"] + v["technology"], v["health_wellness"]]
            tot = sum(cats) or 1.0
            inc = max(v["monthly_income"] + v["financial_aid"], 1.0)
            X.append([c / tot for c in cats] + [float(np.log1p(tot / inc))])
    return np.array(X, float)


class Profiler:
    def __init__(self):
        X = _rows()
        self.sc = StandardScaler().fit(X)
        Z = self.sc.transform(X)
        best = None
        self.scores = {}
        for k in (3, 4, 5):
            km = KMeans(n_clusters=k, n_init=10, random_state=0).fit(Z)
            s = float(silhouette_score(Z, km.labels_))
            self.scores[k] = round(s, 3)
            if best is None or s > best[0]:
                best = (s, k, km)
        self.silhouette, self.k, self.km = best
        cz = self.km.cluster_centers_
        self.labels = []
        for i in range(self.k):
            j = int(np.argmax(cz[i]))
            self.labels.append(FEATS[j])
        sizes = np.bincount(self.km.labels_, minlength=self.k)
        self.sizes = [int(s) for s in sizes]
        self.mean_ratio = float(X[:, -1].mean())

    def place(self, shares, ratio):
        x = np.array([[shares.get(f, 0.0) for f in FEATS[:-1]] + [ratio]])
        z = self.sc.transform(x)
        d = np.linalg.norm(self.km.cluster_centers_ - z, axis=1)
        order = np.argsort(d)
        return int(order[0]), float(d[order[0]]), int(order[1])


_P = None


def profiler():
    global _P
    if _P is None:
        _P = Profiler()
    return _P


MAP = {"food": "food", "transport": "transport", "study": "study", "entertainment": "entertainment", "shopping": "shopping", "other": "shopping", "utilities": "shopping", "health": "health"}


def assess(c, uid, today, lang="en"):
    from datetime import timedelta
    from app.services import ledger, periods
    rows = c.execute("SELECT category, SUM(amount) s FROM transactions WHERE user_id=? AND date BETWEEN ? AND ? AND category NOT IN ('rent','saving') GROUP BY category",
                     ((uid), (today - timedelta(days=29)).isoformat(), today.isoformat())).fetchall()
    tot = sum(r["s"] for r in rows)
    if tot < 50 or len(rows) < 2:
        return {"enough_data": False, "reason": "Add about a month of spending to see this."}
    shares = {}
    for r in rows:
        k = MAP.get(r["category"])
        if k:
            shares[k] = shares.get(k, 0.0) + r["s"] / tot
    p = periods.get_profile(c, uid)
    inc = float(p["monthly_allowance"] or 0)
    ratio = float(np.log1p(tot / inc)) if inc > 0 else profiler().mean_ratio
    pr = profiler()
    i, dist, j = pr.place(shares, ratio)
    lab = pr.labels[i]
    soft = pr.silhouette < 0.25
    return {"enough_data": True, "profile": NAMES[lab], "profile_key": lab, "second_closest": NAMES[pr.labels[j]], "distance": round(dist, 2),
            "tip": TIPS[lab][1 if lang == "bm" else 0], "shares": {k: round(v, 2) for k, v in shares.items()},
            "model": {"k": pr.k, "silhouette": round(pr.silhouette, 3), "cluster_sizes": pr.sizes, "soft_clusters": soft,
                      "data": "Kaggle student_spending.csv (fictional/synthetic, 1000 rows)"},
            "caveat": "Clusters are soft: read this as 'closest profile', not a fixed type." if soft else "Moderately separated clusters."}
