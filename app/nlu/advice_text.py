"""Monthly spending advice in three voices: English (en), Bahasa Malaysia (bm) and Manglish/rojak (rojak).

Numbers come from services.insights (rule-based, from the student's own ledger). This module only decides
WHICH voice to answer in and renders the sentences, so the advice stays explainable in every language.
"""
import re

EN_MARKERS = set(
    "the my is how much spent this month should can what advice tips give me am i spend too review monthly doing budget "
    "money manage save saving help please show check where went total do you your are was have".split()
)
_ADVICE = re.compile(r"\b(advice|advise|nasihat|tips?|cadangan|review|feedback|analy[sz]e|analisis|boros|jimat|urus|manage|coach|okay ke|ok ke|ok tak|how am i doing|macam mana belanja)\b", re.I)
_MONTH = re.compile(r"\b(this month|monthly|month|bulan\s*(?:ni|ini)|bulanan|sebulan|bulan)\b", re.I)


_PLAIN = re.compile(r"\b(nasihat|advice|advise|cadangan|tips?|review|feedback|coach|analy[sz]e|analisis)\b", re.I)
_HOWTO = re.compile(r"\b(?:cara|tip|tips|macam mana nak|camna nak|cmne nk|how to|how do i|how can i|teknik|kaedah)\s+(?:\w+\s+)?(?:spend|spending|guna|gunakan|urus|uruskan|belanja|berbelanja|manage|use|handle|budget)\s+(?:my\s+)?(?:duit|wang|money|belanja)\b|\bpandai\s+(?:guna|urus|spend)\s+duit\b", re.I)
_REPORT = re.compile(r"%|\b(?:target|sasaran|bajet|budget|vs|versus|score|skor)\b", re.I)
_AMT = re.compile(r"(?:rm|myr)\s*\d|\d\s*(?:ringgit|rm)\b", re.I)


# Topics a student may ask any chatbot about that have nothing to do with their money. Found by testing ~85 general questions
# (ChatGPT-style conversation dataset): 'digital marketing tips?' and 'book summary' were answered with spending advice / a spending summary.
_OFF_TOPIC = re.compile(r"\b(marketing|seo|interview|resume|cv|health|healthy|exercise|workout|fitness|engineering|public speaking|speak confidently|iphone|ios|android|"
                        r"focus|time management|productivity|books?|novels?|programming|python|coding|code|recursion|cloud|aws|azure|games?|gaming|movies?|songs?|music|"
                        r"singers?|travel|weather|news|sleep|safe online|encryption|password|hack(?:ing)?|battery|startup|career)\b", re.I)
_MONEYISH = re.compile(r"\b(rm|myr|ringgit|duit|wang|bayar|belanja|beli|harga|gaji|elaun|bil|sewa|bajet|budget|simpan|jimat|hutang|loan|baki|price|pay|paid|buy|"
                       r"bought|spent|spend|spending|cost|salary|save|saving|savings|cash|money|bank|allowance|expense|expenses|balance|pocket money|ptptn)\b|\d", re.I)


def is_off_topic(text):
    """True for a clearly non-money subject ('digital marketing tips', 'book summary'). Any money word keeps it in scope."""
    return bool(_OFF_TOPIC.search(text) and not _MONEYISH.search(text))


def is_monthly_advice(text, has_category=False):
    """A request for advice (any wording) or a pasted advice report. A specific category ('jimat makan') is left to reduce_spending."""
    if is_off_topic(text):
        return False
    if _REPORT.search(text) and len(_AMT.findall(text)) >= 2:
        return True                      # student pasted the advice back: answer with fresh advice, never log it as expenses
    if _HOWTO.search(text) and not _AMT.search(text):
        return True
    if any(ch.isdigit() for ch in text) or has_category:
        return False
    return bool(_PLAIN.search(text) or (_ADVICE.search(text) and _MONTH.search(text)))


def detect_style(text, lang="en"):
    """rojak = both English and Malay cues in one message (how most students actually type)."""
    from app.services.chat import BM_MARKERS
    toks = set(re.findall(r"[a-z]+", text.lower()))
    bm, en = toks & BM_MARKERS, toks & EN_MARKERS
    if bm and en:
        return "rojak"
    return "bm" if bm or lang == "bm" else "en"


TAG_LINE = {
    "velocity": {"en": "is going too fast", "bm": "terlalu laju", "rojak": "laju sangat"},
    "surge": {"en": "jumps on weekends", "bm": "naik waktu hujung minggu", "rojak": "naik bila weekend"},
    "leak": {"en": "is leaking through small buys", "bm": "bocor sebab beli kecil-kecil", "rojak": "bocor sebab beli kecik-kecik"},
    "buffer": {"en": "is under control", "bm": "terkawal", "rojak": "okay, terkawal"},
    "flow": {"en": "is steady", "bm": "stabil", "rojak": "steady je"},
}
BAND = {
    "Great": {"en": "Great", "bm": "Bagus", "rojak": "Bagus"},
    "Steady": {"en": "Steady", "bm": "Stabil", "rojak": "Steady"},
    "Needs care": {"en": "Needs care", "bm": "Perlu jaga", "rojak": "Kena jaga sikit"},
    "Tight": {"en": "Tight", "bm": "Ketat", "rojak": "Ketat"},
}
TIP = {   # one short action per category, per voice
    "food": {"en": "Cook or tapau 3 days a week.", "bm": "Masak atau tapau 3 hari seminggu.", "rojak": "Masak atau tapau 3 hari seminggu."},
    "transport": {"en": "Take the bus or LRT. Keep Grab for late nights.", "bm": "Naik bas atau LRT. Simpan Grab untuk malam.", "rojak": "Naik bas atau LRT. Grab untuk malam je."},
    "entertainment": {"en": "Pick one paid outing a month. Go free for the rest.", "bm": "Pilih satu hiburan berbayar sebulan. Yang lain cari yang percuma.", "rojak": "Satu outing berbayar sebulan. Lain cari yang free."},
    "shopping": {"en": "Wait 24 hours before you buy.", "bm": "Tunggu 24 jam sebelum beli.", "rojak": "Tunggu 24 jam sebelum beli."},
    "utilities": {"en": "Top up once, not many small times.", "bm": "Top-up sekali, jangan banyak kali.", "rojak": "Top-up sekali je, jangan banyak kali."},
    "study": {"en": "Buy used books. Share print costs.", "bm": "Beli buku terpakai. Kongsi kos cetak.", "rojak": "Beli buku second-hand. Share kos print."},
    "health": {"en": "Try the campus clinic first.", "bm": "Cuba klinik kampus dahulu.", "rojak": "Cuba klinik kampus dulu."},
    "rent": {"en": "Share bills fairly or find a cheaper room.", "bm": "Bahagi bil dengan adil atau cari bilik murah.", "rojak": "Share bil adil-adil atau cari bilik murah."},
    "other": {"en": "Check what is in 'other'. It hides small leaks.", "bm": "Semak apa dalam 'other'. Ia sorok kebocoran.", "rojak": "Check apa dalam 'other'. Selalu sorok bocor."},
}
QUICK = {"en": ["Weekly summary", "Saving tips", "How much is left?"], "bm": ["Ringkasan minggu ni", "Tips jimat", "Baki berapa?"], "rojak": ["Summary minggu ni", "Tips jimat", "Baki berapa?"]}
EMPTY = {
    "en": "Log a few expenses first, e.g. 'spent RM8 on lunch'.",
    "bm": "Catat beberapa belanja dulu, contoh 'belanja RM8 makan'.",
    "rojak": "Log beberapa expense dulu, contoh 'spent RM8 on lunch'.",
}


def _rm(x):
    return f"RM{x:,.0f}" if abs(x) >= 100 else f"RM{x:.2f}".replace(".00", "")


def keyed_actions(d, s):
    """Concrete recommendations as (key, text), most valuable first (before any learned re-ranking)."""
    per, r = d["period"], d["runway"]
    el, dl, ln = max(per["elapsed"], 1), r["days_left"], per["length"]
    out, used = [], set()
    hot = [c for c in sorted(d["categories"], key=lambda c: -c["ratio"]) if c["ratio"] > 1.15 or c["tag"]["key"] in ("velocity", "surge")][:2]
    for c in hot:
        rate = c["period_actual"] / el
        goal = c["budget"] / ln
        sav = rate * .2 * dl
        cat = c["category"]
        used.add(cat)
        tip = TIP.get(cat, TIP["other"])[s]
        out.append((f"cut:{cat}", {"en": f"Spend less on {cat}: about {_rm(goal)}/day instead of {_rm(rate)}/day. Saves ~{_rm(sav)}. {tip}",
                    "bm": f"Kurangkan {cat}: sekitar {_rm(goal)}/hari, bukan {_rm(rate)}/hari. Jimat ~{_rm(sav)}. {tip}",
                    "rojak": f"Kurangkan {cat}: around {_rm(goal)}/hari, bukan {_rm(rate)}/hari. Save ~{_rm(sav)}. {tip}"}[s]))
    leaks = [c for c in d["categories"] if c["leak"]["on"]]
    if leaks:
        lk = max(leaks, key=lambda c: c["leak"]["amount"])
        sav = lk["leak"]["per_month"] * .5
        out.append((f"leak:{lk['category']}", {"en": f"Many small {lk['category']} buys add up. Buy in one go instead. Saves about {_rm(sav)} a month.",
                    "bm": f"Banyak pembelian kecil {lk['category']} bertambah. Beli sekali gus. Jimat kira-kira {_rm(sav)} sebulan.",
                    "rojak": f"Banyak beli kecik {lk['category']} tu bertambah. Beli sekali je. Save around {_rm(sav)} sebulan."}[s]))
    safe = max(r["balance"], 0) / dl
    if not r["covers"]:
        out.append(("hold_daily", {"en": f"Keep spending to {_rm(safe)} a day so your money lasts until your next allowance.",
                    "bm": f"Hadkan belanja {_rm(safe)} sehari supaya duit cukup sampai elaun seterusnya.",
                    "rojak": f"Hadkan belanja {_rm(safe)} sehari supaya duit cukup sampai next allowance."}[s]))
    else:
        surplus = r["balance"] - r["burn"] * dl
        if surplus > 20:
            out.append(("to_savings", {"en": f"You're doing well. Move {_rm(surplus * .5)} to savings and keep spending under {_rm(safe)} a day.",
                        "bm": f"Bagus. Pindah {_rm(surplus * .5)} ke simpanan dan belanja bawah {_rm(safe)} sehari.",
                        "rojak": f"Bagus. Pindah {_rm(surplus * .5)} ke savings, belanja bawah {_rm(safe)} sehari."}[s]))
    if not out:
        focus = max(d["categories"], key=lambda c: c["ratio"])["category"] if d["categories"] else "other"
        out.append((f"tip:{focus}", TIP.get(focus, TIP["other"])[s]))
    return out


def actions(d, s, ranker=None):
    """Top-3 action texts. `ranker` (e.g. the learned bandit) may re-order the candidates; default keeps value order."""
    items = keyed_actions(d, s)
    if ranker:
        items = ranker(items)
    return [t for _, t in items[:3]]


def top_keyed(d, s, ranker=None):
    items = keyed_actions(d, s)
    return (ranker(items) if ranker else items)[:3]


def lines(d, style, ranker=None):
    """d = insights.build(..., tf='monthly'). Returns [(kind, text)]; kind is head/score/hot/calm/leak/runway/tip/empty."""
    s = style if style in ("en", "bm", "rojak") else "en"
    t, per = d["totals"], d["period"]
    if t["actual"] <= 0:
        return [("empty", EMPTY[s])]
    pct = round(t["ratio"] * 100)
    proj = t["actual"] / max(per["elapsed"], 1) * per["length"]
    budget = d["basis"]["amount"]
    sc = d["score"]
    cats = sorted(d["categories"], key=lambda c: -c["ratio"])
    hot = [c for c in cats if c["tag"]["key"] in ("velocity", "surge", "leak")][:2]
    calm = [c for c in cats if c["tag"]["key"] in ("buffer", "flow")]
    leaks = [c for c in d["categories"] if c["leak"]["on"]]
    r = d["runway"]
    L = []
    L.append(("head", {"en": f"📅 Your month so far: you spent {_rm(t['actual'])} out of {_rm(t['target'])} planned ({pct}%). At this pace the month ends near {_rm(proj)} (budget {_rm(budget)}).",
              "bm": f"📅 Bulan ni setakat ini: belanja {_rm(t['actual'])} daripada {_rm(t['target'])} dirancang ({pct}%). Kalau macam ni, hujung bulan sekitar {_rm(proj)} (bajet {_rm(budget)}).",
              "rojak": f"📅 Review bulan ni: dah spend {_rm(t['actual'])} daripada {_rm(t['target'])} plan ({pct}%). Kalau macam ni, hujung bulan around {_rm(proj)} (bajet {_rm(budget)})."}[s]))
    L.append(("score", {"en": f"🎯 Score: {sc['overall']}/100 ({BAND[sc['band']]['en']}).",
              "bm": f"🎯 Skor: {sc['overall']}/100 ({BAND[sc['band']]['bm']}).",
              "rojak": f"🎯 Skor: {sc['overall']}/100 ({BAND[sc['band']]['rojak']})."}[s]))
    for c in hot:
        L.append(("hot", f"⚠️ {c['category'].title()} {TAG_LINE[c['tag']['key']][s]} ({_rm(c['actual'])} of {_rm(c['target'])})."))
    if not hot and calm:
        L.append(("calm", {"en": f"✅ All good. {calm[0]['category'].title()} {TAG_LINE[calm[0]['tag']['key']]['en']}.",
                  "bm": f"✅ Semua okay. {calm[0]['category'].title()} {TAG_LINE[calm[0]['tag']['key']]['bm']}.",
                  "rojak": f"✅ Semua okay. {calm[0]['category'].title()} {TAG_LINE[calm[0]['tag']['key']]['rojak']}."}[s]))
    if leaks:
        lk = max(leaks, key=lambda c: c["leak"]["amount"])
        L.append(("leak", {"en": f"💧 {lk['leak']['count']} small {lk['category']} buys added up to {_rm(lk['leak']['amount'])}.",
                  "bm": f"💧 {lk['leak']['count']} pembelian kecil {lk['category']} jumlah {_rm(lk['leak']['amount'])}.",
                  "rojak": f"💧 {lk['leak']['count']} kali beli kecik {lk['category']} total {_rm(lk['leak']['amount'])}."}[s]))
    if r["days"] is not None:
        dd = round(r["days"])
        short = max(1, round(r["days_left"] - r["days"]))
        if r["covers"]:
            L.append(("runway", {"en": f"🛡 Your money should last until your next allowance ({r['days_left']} days).",
                      "bm": f"🛡 Duit anda cukup sampai elaun seterusnya ({r['days_left']} hari).",
                      "rojak": f"🛡 Duit cukup sampai next allowance ({r['days_left']} hari)."}[s]))
        else:
            L.append(("runway", {"en": f"⏳ Your money may run out {short} day(s) before your next allowance.",
                      "bm": f"⏳ Duit mungkin habis {short} hari sebelum elaun seterusnya.",
                      "rojak": f"⏳ Duit mungkin habis {short} hari sebelum next allowance."}[s]))
    head = {"en": "💡 What to do:", "bm": "💡 Apa nak buat:", "rojak": "💡 Apa nak buat:"}[s]
    L.append(("actions_head", head))
    for i, t_ in enumerate(actions(d, s, ranker), 1):
        L.append(("action", f"{i}. {t_}"))
    return L


def render(d, style, ranker=None):
    return "\n".join(t for _, t in lines(d, style, ranker))


_OPEN = {"en": "Okay, let me look at your month 👀", "bm": "Okay, saya tengok bulan awak ya 👀", "rojak": "Okay, aku tengok bulan kau ya 👀"}
_GOOD = {"en": "Nice, you're doing well! Keep it up 💪", "bm": "Bagus, awak urus duit dengan baik! Teruskan 💪", "rojak": "Bagus, kau urus duit okay! Teruskan 💪"}
_WARN = {"en": "Don't worry, small changes help. Start with the first tip 🙂", "bm": "Jangan risau, perubahan kecil pun membantu. Mula dengan tip pertama 🙂", "rojak": "Jangan risau, small changes pun membantu. Start dengan tip pertama 🙂"}


def chat_render(d, style, ranker=None):
    """Chat-only version: same facts, wrapped like a friend talking."""
    L_ = lines(d, style, ranker)
    s = style if style in ("en", "bm", "rojak") else "en"
    if L_[0][0] == "empty":
        return L_[0][1]
    ok = d["score"]["overall"] >= 60 and d["runway"]["covers"]
    return _OPEN[s] + "\n" + "\n".join(t for _, t in L_) + "\n" + (_GOOD[s] if ok else _WARN[s])


def short(d, style, ranker=None):
    """Notification body: month pace + the one thing to watch + the next step."""
    L = lines(d, style, ranker)
    keep = [t for k, t in L if k == "head"]
    keep += [t for k, t in L if k in ("hot", "leak", "calm")][:1]
    keep += [t for k, t in L if k in ("action", "empty")][:2]
    return "\n".join(keep)


def recent_style(c, uid):
    """Voice the student actually types in (last 8 chat messages); default English."""
    rows = [r["message"] for r in c.execute("SELECT message FROM chatbot_interactions WHERE user_id=? ORDER BY id DESC LIMIT 8", (uid,))]
    votes = {"en": 0, "bm": 0, "rojak": 0}
    for m in rows:
        votes[detect_style(m)] += 1
    return max(votes, key=votes.get) if rows else "en"


TITLE = {"en": "Your money advice", "bm": "Nasihat duit untuk kamu", "rojak": "Money advice untuk you"}
