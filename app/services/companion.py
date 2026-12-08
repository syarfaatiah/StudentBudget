"""Rule-based small talk + life-context replies (works with no API key).

Handles what students actually type besides expenses: feelings, plans to spend ("self reward", trip, outing),
thanks/bye/jokes, simple maths, date/time. Money figures are passed in from the ledger, never invented.
Replies come in three voices: en / bm / rojak (mixed), chosen by the caller."""
import re
from datetime import datetime, timedelta, timezone

CRISIS = re.compile(r"\b(?:bunuh diri|suicid\w*|kill myself|nak mati|self[- ]?harm|end my life|tak nak hidup|taknak hidup)\b", re.I)
STRESS = re.compile(r"\b(?:stress\w*|stres\w*|tension|serabut|pening|burn ?out|overwhelm\w*|tertekan|sstress|sngt stress|moody)\b", re.I)
TIRED = re.compile(r"\b(?:penat|letih|lesu|exhausted|tired|drained|mengantuk|ngantuk)\b", re.I)
SAD = re.compile(r"\b(?:sedih|sad|down|kecewa|menangis|nangis|lonely|sunyi|homesick|rindu rumah|frust\w*|putus asa)\b", re.I)
HAPPY = re.compile(r"\b(?:happy|gembira|seronok|yay|alhamdulillah|lulus|excited|best gila|dapat a)\b", re.I)
BORED = re.compile(r"\b(?:bosan|bored|boring)\b", re.I)
TREAT = re.compile(r"\b(?:self[- ]?reward|reward (?:myself|diri)|treat (?:myself|diri)|healing|me ?time|jalan[- ]?jalan|trip|holiday|bercuti|cuti[- ]?cuti|"
                   r"outing|hang ?out|lepak|wayang|movie|konsert|concert|disneyland|universal studios|theme ?park|birthday|hari jadi|party|"
                   r"getaway|staycation|vacation|makan[- ]?makan|ajak (?:pergi|keluar|aku)|pergi (?:mana|jalan))\b", re.I)
TRIP = re.compile(r"\b(?:disneyland|universal|theme ?park|trip|holiday|bercuti|getaway|staycation|vacation|konsert|concert)\b", re.I)
THANKS = re.compile(r"\b(?:thanks?|thank you|thx|tq|terima kasih|makasih)\b", re.I)
BYE = re.compile(r"\b(?:bye|goodbye|see you|jumpa lagi|selamat tinggal|babai|dah la|cau)\b", re.I)
HOWRU = re.compile(r"\b(?:how are you|how r u|apa khabar|apa kabar|kau okay|awak okay|sihat tak)\b", re.I)
WHOAMI = re.compile(r"\b(?:who are you|siapa kau|siapa awak|siapa kamu|what are you|kau siapa|awak siapa|nama kau|your name|nama awak)\b", re.I)
JOKE = re.compile(r"\b(?:joke|lawak|buat lawak|funny|gurau)\b", re.I)
TIME = re.compile(r"\b(?:what time|pukul berapa|jam berapa|time now|masa sekarang)\b", re.I)
DATE = re.compile(r"\b(?:what(?:'s| is) (?:the )?date|today'?s date|hari apa|tarikh (?:hari ni|hari ini|berapa)|what day)\b", re.I)
CALC = re.compile(r"^[\s\d.,+\-*/x×÷()%^]+$")

JOKES = [
    ("Why did the student bring a ladder to class? To reach the high marks 😄", "Kenapa pelajar bawa tangga ke kelas? Nak capai markah tinggi 😄"),
    ("Allowance and I have one thing in common: we both disappear by the 3rd week 😅", "Elaun dengan aku sama: dua-dua hilang minggu ketiga 😅"),
    ("Instant noodles: the original student investment, guaranteed returns of 2 minutes 🍜", "Maggi: pelaburan pelajar paling setia, pulangan 3 minit je 🍜"),
]


def _pick(style, en, bm, rojak=None):
    return bm if style == "bm" else (rojak or f"{bm}") if style == "rojak" else en


def mood_of(text):
    for name, rx in (("stress", STRESS), ("tired", TIRED), ("sad", SAD), ("bored", BORED), ("happy", HAPPY)):
        if rx.search(text):
            return name
    return None


def is_crisis(text):
    return bool(CRISIS.search(text))


GIFT = re.compile(r"\b(?:hadiah|hadiahkan|gift|present|belikan|belanja (?:mak|ayah|ibu|bapa|parents|family|keluarga)|surprise)\b", re.I)
_WANT_AMT = re.compile(r"\b(?:nak|hendak|want|wanna)\s+(?!simpan|save|set|catat|bayar hutang)\w+(?:\s+\w+){0,3}\s+(?:rm|myr)\s*\d", re.I)


def wants_gift(text):
    return bool(GIFT.search(text))


def _vary(style, variants):
    """Pick one variant at random so the bot does not repeat itself. variants = [(en, bm, rojak), ...]"""
    import random
    en, bm, rj = random.choice(variants)
    return _pick(style, en, bm, rj)


def wish_reply(text, style, facts=None):
    """Plans like a holiday, a gift for parents or a self-reward, with no price yet: react like a person,
    show what is safe to spend from the real balance, then ask for the cost."""
    gift, trip = wants_gift(text), bool(TRIP.search(text))
    if gift:
        op = [("Aww, a gift for your parents, that's so thoughtful 🥹", "Aww, hadiah untuk ibu bapa, baiknya awak 🥹", "Aww, hadiah untuk parents, baiknya kau 🥹"),
              ("That's a lovely thought! Parents will appreciate it 💛", "Cantik niat awak! Ibu bapa mesti hargai 💛", "Cantik niat kau! Parents mesti hargai 💛"),
              ("Nice, giving something to your parents is always worth it.", "Bagus, bagi hadiah pada ibu bapa memang berbaloi.", "Bagus, bagi hadiah kat parents memang berbaloi.")]
    elif trip:
        op = [("A break sounds great! 🌴", "Bercuti? Best tu! 🌴", "Bercuti? Best tu! 🌴"),
              ("Ooh, trip plans! Fun, but it needs a little prep 😄", "Ooh, plan trip! Seronok, tapi kena bersedia sikit 😄", "Ooh, plan trip! Seronok, tapi kena prepare sikit 😄"),
              ("You deserve a holiday. Let's make sure your wallet is ready too.", "Awak layak bercuti. Jom pastikan dompet pun bersedia.", "Kau layak bercuti. Jom pastikan dompet pun ready.")]
    else:
        op = [("Treating yourself is totally fine 😊", "Hadiahkan diri sekali-sekala tak salah 😊", "Self reward sekali-sekala tak salah 😊"),
              ("You've earned a little reward 🎉", "Awak dah penat, layak dapat reward 🎉", "Kau dah penat, layak dapat reward 🎉"),
              ("Good idea, a small reward keeps you going!", "Idea bagus, reward kecil bagi semangat!", "Idea bagus, reward kecik bagi semangat!")]
    out = [_vary(style, op)]
    if facts and facts.get("balance", 0) > 0:
        cap = treat_cap(facts)
        out.append(_vary(style, [
            (f"Right now you have {_rm(facts['balance'])} for {facts['days_remaining']} days, so about RM{cap} is a safe amount for this.",
             f"Sekarang awak ada {_rm(facts['balance'])} untuk {facts['days_remaining']} hari, jadi sekitar RM{cap} selamat untuk ini.",
             f"Sekarang kau ada {_rm(facts['balance'])} untuk {facts['days_remaining']} hari, so around RM{cap} selamat untuk ni."),
            (f"With {_rm(facts['balance'])} left for {facts['days_remaining']} days, I'd keep this under RM{cap}.",
             f"Dengan baki {_rm(facts['balance'])} untuk {facts['days_remaining']} hari, saya cadang bawah RM{cap}.",
             f"Dengan baki {_rm(facts['balance'])} untuk {facts['days_remaining']} hari, aku cadang bawah RM{cap}.")]))
    elif facts is not None:
        out.append(_pick(style, "Your balance is RM0 right now, so go for free or very cheap ideas first.", "Baki awak RM0 sekarang, jadi pilih idea percuma atau murah dulu.", "Baki kau RM0 sekarang, so pilih idea free atau murah dulu."))
    else:
        out.append(_pick(style, "Add your allowance first and I can tell you what you can safely spend.", "Tambah elaun dulu dan saya boleh beritahu berapa selamat untuk dibelanja.", "Add elaun dulu, nanti aku boleh beritahu berapa selamat untuk spend."))
    if trip:
        out.append(_vary(style, [
            ("For a trip, tell me the rough cost and the month, and I'll work out how much to save each month.",
             "Untuk trip, bagitahu anggaran kos dan bulan, nanti saya kira simpan berapa sebulan.",
             "Untuk trip, bagitahu anggaran kos dan bulan, nanti aku kira simpan berapa sebulan.")]))
    else:
        out.append(_vary(style, [
            ("What are you thinking of buying, and how much is it?", "Awak fikir nak beli apa, dan berapa harganya?", "Kau fikir nak beli apa, dan berapa harga dia?"),
            ("Tell me the price and I'll check if it fits.", "Bagitahu harganya, saya semak muat atau tak.", "Bagitahu harga dia, aku check muat ke tak."),
            ("How much are you planning to spend?", "Berapa awak plan nak belanja?", "Berapa kau plan nak spend?")]))
    return "\n".join(out), "wish", ["split bill", "baki berapa?"]


def wants_treat(text):
    return bool(TREAT.search(text))


def matches(text):
    """Strong rule match (used to skip the model's shaky 'did you mean...?' guess)."""
    return bool(is_crisis(text) or wants_treat(text) or wants_gift(text) or mood_of(text) or THANS_OR_BYE(text))


def THANS_OR_BYE(text):
    return bool(THANKS.search(text) or BYE.search(text) or HOWRU.search(text) or WHOAMI.search(text) or JOKE.search(text))


def safe_calc(text):
    t = text.strip().rstrip("=?").replace(",", "").replace("\u00d7", "*").replace("\u00f7", "/")
    t = re.sub(r"^(?:berapa|calc(?:ulate)?|kira|what is|what's)\s+", "", t, flags=re.I)
    t = re.sub(r"\b(?:rm|myr)\s*(?=\d)", "", t, flags=re.I)
    t = re.sub(r"\s*(?:percent|peratus|per cent)\s*", "%", t, flags=re.I)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*(?:of|daripada|dari)\s*(\d+(?:\.\d+)?)", r"(\1/100*\2)", t, flags=re.I)
    t = re.sub(r"(?<=\d)\s*x\s*(?=\d)", "*", t, flags=re.I)
    if not t or not CALC.match(t) or not re.search(r"\d", t) or not re.search(r"[+\-*/%]", t) or "**" in t or "^" in t:
        return None
    try:
        v = eval(t, {"__builtins__": {}}, {})  # only digits and + - * / ( ) % . pass CALC
    except Exception:
        return None
    if isinstance(v, complex) or abs(v) > 1e12:
        return None
    return round(float(v), 4)


_ARITH = re.compile(r"^[\s\d.,+\-*/x\u00d7\u00f7()%^]+$")


def calc_problem(text):
    """Arithmetic the calculator refuses (divide by zero, powers, huge numbers): a polite reply instead of a wrong route."""
    t = text.strip().rstrip("=?")
    if safe_calc(text) is not None or not re.search(r"\d\s*(?:\*\*|\^|/|\u00f7)\s*[\d(]", t) or not _ARITH.match(t.replace("**", "^")):
        return None
    return "I can't calculate that one (divide by zero, a power or a number that is too big). Try simple + - x / or a percentage, e.g. '15% of 200'."


def _rm(x):
    return f"RM{x:,.2f}"


def treat_cap(f):
    """A modest treat budget from real ledger figures: ~15% of balance, never more than 3 days' safe spend."""
    if not f or f.get("balance", 0) <= 0:
        return 0
    cap = min(f["balance"] * 0.15, f["safe_daily_limit"] * 3)
    return max(5, int(round(cap / 5.0) * 5))


def respond(text, style, facts=None, now=None):
    """Return (reply, kind, quick) or None. `facts` = periods.burn_rate dict (or None for new users)."""
    t = text.strip()
    if is_crisis(t):
        return (_pick(style,
                      "I'm really sorry you're feeling this way, and I'm glad you told me. You don't have to carry it alone. Please talk to someone now: Befrienders KL 03-7627 2929 (24 hours) or Talian Kasih 15999. If you're in immediate danger, call 999. Is there a friend or family member you can be with right now?",
                      "Saya sedih dengar awak rasa macam ni, dan saya hargai awak bagitahu. Awak tak perlu tanggung sorang-sorang. Tolong hubungi seseorang sekarang: Befrienders KL 03-7627 2929 (24 jam) atau Talian Kasih 15999. Jika dalam bahaya segera, call 999. Ada kawan atau keluarga yang boleh temankan awak sekarang?",
                      "Aku sedih dengar kau rasa macam ni, thanks sebab bagitahu. Kau tak payah tanggung sorang-sorang. Please contact someone sekarang: Befrienders KL 03-7627 2929 (24 jam) atau Talian Kasih 15999. Kalau bahaya, call 999. Ada kawan atau family yang boleh temankan kau sekarang?"),
                "crisis", [])
    cp = calc_problem(t)
    if cp:
        return (cp, "calc", [])
    c = safe_calc(t)
    if c is not None:
        v = int(c) if c == int(c) else c
        return (_pick(style, f"= {v:,}", f"= {v:,}"), "calc", [])
    if TIME.search(t):
        n = (now or datetime.now(timezone(timedelta(hours=8)))).strftime("%I:%M %p")
        return (_pick(style, f"It's about {n} (Malaysia time).", f"Sekarang lebih kurang {n} (waktu Malaysia)."), "time", [])
    if DATE.search(t):
        n = now or datetime.now(timezone(timedelta(hours=8)))
        days_bm = ["Isnin", "Selasa", "Rabu", "Khamis", "Jumaat", "Sabtu", "Ahad"]
        return (_pick(style, f"Today is {n.strftime('%A, %d %B %Y')}.", f"Hari ini {days_bm[n.weekday()]}, {n.strftime('%d/%m/%Y')}."), "date", [])
    if JOKE.search(t):
        en, bm = JOKES[(len(t) + (now.minute if now else 0)) % len(JOKES)]
        return (bm if style == "bm" else en, "joke", [])
    if THANKS.search(t):
        return (_pick(style, "You're welcome! 😊 Shout anytime.", "Sama-sama! 😊 Panggil je bila-bila.", "Sama-sama! 😊 Shout je bila-bila."), "thanks", [])
    if BYE.search(t):
        return (_pick(style, "See you! Remember to log today's spending 👋", "Jumpa lagi! Jangan lupa catat belanja hari ni 👋", "Jumpa lagi! Jangan lupa log belanja hari ni 👋"), "bye", [])
    if HOWRU.search(t):
        return (_pick(style, "I'm good, thanks for asking! How's your week, and your wallet?", "Alhamdulillah okay! Awak macam mana, minggu ni dan dompet?", "Okay je! Kau macam mana, minggu ni dengan dompet?"), "howru", [])
    if WHOAMI.search(t):
        return (_pick(style, "I'm Sen 🌱, the little coin that lives in StudentBudget and your budgeting buddy. I log spending, check your balance, give advice, and chat about other stuff too.",
                      "Saya Sen 🌱, syiling kecil dalam StudentBudget dan kawan bajet awak. Saya catat belanja, semak baki, bagi nasihat, dan boleh berborak pasal hal lain juga.",
                      "Aku Sen 🌱, syiling kecil dalam StudentBudget, buddy bajet kau. Aku boleh log belanja, check baki, bagi advice, and boleh borak hal lain jugak."), "identity", [])

    mood, treat = mood_of(t), wants_treat(t)
    if (treat or wants_gift(t)) and not mood:
        return wish_reply(t, style, facts)
    if not (mood or treat):
        return None
    out = []
    if mood == "sad":
        out.append(_vary(style, [
            ("I'm sorry you're feeling sad 💛 Do you want to tell me what happened? I'm here to listen.",
             "Saya simpati awak sedih 💛 Nak cerita apa yang berlaku? Saya sedia dengar.",
             "Aku simpati kau sedih 💛 Nak cerita apa jadi? Aku ada je nak dengar."),
            ("That sounds really hard 💛 You don't have to handle it alone. Talking to a friend or family can help too.",
             "Bunyinya memang berat 💛 Awak tak perlu tanggung seorang. Berbual dengan kawan atau keluarga pun membantu.",
             "Bunyi memang berat 💛 Kau tak payah tanggung sorang-sorang. Borak dengan kawan atau family pun membantu."),
            ("Aw, sending you a hug 🫂 Want to talk about it, or shall I distract you with something light?",
             "Aw, peluk jauh 🫂 Nak cerita, atau nak saya bagi sesuatu yang ringan untuk lupakan sekejap?",
             "Aw, peluk jauh 🫂 Nak cerita, atau nak aku bagi benda ringan untuk lupakan sekejap?")]))
    elif mood == "tired":
        out.append(_vary(style, [
            ("You sound tired 😴 Please rest. Sleep and water first, everything else can wait.",
             "Awak nampak penat 😴 Rehat dulu ya. Tidur dan minum air dulu, yang lain boleh tunggu.",
             "Kau nampak penat 😴 Rehat dulu ya. Tidur dan minum air dulu, lain boleh tunggu."),
            ("Long day? 😮‍💨 Take a proper break. Even 20 minutes helps.",
             "Hari yang panjang? 😮‍💨 Ambil rehat betul-betul. 20 minit pun membantu.",
             "Hari panjang ke? 😮‍💨 Ambil rehat betul-betul. 20 minit pun membantu."),
            ("I get it, that sounds exhausting 😔 Don't push yourself. Take a short break.", "Faham, memang memenatkan 😔 Jangan paksa diri, rehat sekejap.", "Faham, memang memenatkan 😔 Jangan paksa diri, rehat kejap.")]))
    elif mood == "stress":
        out.append(_vary(style, [
            ("That sounds stressful 😔 Take a deep breath. One small thing at a time.",
             "Bunyinya memang tertekan 😔 Tarik nafas dalam-dalam. Satu benda kecil dulu.",
             "Bunyi stress gila 😔 Tarik nafas dalam-dalam. Satu benda kecil dulu."),
            ("Stress is tough, especially with deadlines. You've got this 💪 Break it into small steps.",
             "Tertekan memang susah, lagi-lagi bila ada tarikh akhir. Awak boleh 💪 Pecahkan kepada langkah kecil.",
             "Stress memang susah, lagi-lagi bila deadline. Kau boleh 💪 Pecah jadi langkah kecil."),
            ("Hey, it's okay to feel overwhelmed. Want to talk, or want a cheap way to unwind?",
             "Takpe rasa terbeban tu normal. Nak berbual, atau nak cara murah untuk tenangkan diri?",
             "Takpe rasa terbeban tu normal. Nak borak, atau nak cara murah untuk relax?")]))
    elif mood == "bored":
        out.append(_pick(style, "Boredom happens! Cheap fixes: a walk, a free campus event, or a movie night in.", "Bosan memang biasa! Cara murah: jalan-jalan, program kampus percuma, atau tengok wayang di bilik.", "Bosan tu normal! Cara murah: jalan-jalan, event kampus free, atau movie night kat bilik."))
    elif mood == "happy":
        out.append(_pick(style, "Love that for you! 🎉", "Seronoknya dengar! 🎉", "Best gila, happy untuk kau! 🎉"))
    quick = []
    if treat:
        cap = treat_cap(facts)
        if facts and facts.get("balance", 0) > 0:
            out.append(_pick(style,
                f"Plan it so it doesn't bite later: you have {_rm(facts['balance'])} for {facts['days_remaining']} days (about {_rm(facts['safe_daily_limit'])}/day). A treat budget of around RM{cap} keeps you safe.",
                f"Rancang supaya tak menyesal nanti: awak ada {_rm(facts['balance'])} untuk {facts['days_remaining']} hari (lebih kurang {_rm(facts['safe_daily_limit'])}/hari). Bajet hadiah sekitar RM{cap} masih selamat.",
                f"Plan dulu supaya tak menyesal hujung bulan: kau ada {_rm(facts['balance'])} untuk {facts['days_remaining']} hari (around {_rm(facts['safe_daily_limit'])}/hari). Treat budget around RM{cap} still selamat."))
            quick = [f"boleh ke belanja RM{cap}?", "baki berapa?"]
        elif facts is not None:
            out.append(_pick(style, "Your balance is at RM0 right now, so go for free or very cheap ideas: picnic, potluck, movie night in. Want me to check support options?",
                             "Baki awak RM0 sekarang, jadi pilih idea percuma atau murah: berkelah, potluck, tengok wayang di bilik. Nak saya semak pilihan bantuan?",
                             "Baki kau RM0 sekarang, so pilih idea free atau murah: picnic, potluck, movie night kat bilik. Nak aku check support options?"))
            quick = ["bantuan kewangan"]
        else:
            out.append(_pick(style, "Add your allowance first and I can tell you what you can safely spend.", "Tambah elaun dulu dan saya boleh beritahu berapa selamat untuk dibelanja.", "Add elaun dulu, nanti aku boleh bagitahu berapa selamat nak belanja."))
        if TRIP.search(t):
            out.append(_pick(style,
                "Bigger outings (tickets + transport + food) add up fast. If it's above your treat budget, save for it over a few weeks or split the cost with friends. I can help split the bill.",
                "Trip besar (tiket + pengangkutan + makan) cepat membesar. Kalau melebihi bajet hadiah, kumpul beberapa minggu atau kongsi kos dengan kawan. Saya boleh bantu bahagi bil.",
                "Trip besar (tiket + transport + makan) cepat naik. Kalau lebih dari treat budget, kumpul dulu few weeks atau share cost dengan kawan. Aku boleh bantu split bill."))
        out.append(_pick(style, "What's the rough cost? Tell me and I'll check if you can afford it.", "Anggaran kosnya berapa? Bagitahu dan saya semak mampu atau tak.", "Anggaran kos berapa? Bagitahu, nanti aku check mampu ke tak."))
        quick = quick + ["split bill"] if quick else ["split bill"]
    return ("\n".join(out), "treat" if treat else "mood", quick)


# ------------------------------------------------------------------ "can I afford ~RM500 out of my RM2000 for the sem?"
_CUE = re.compile(r"\b(?:lepas tak|lepas ke|lepas kah|cukup tak|cukup ke|mampu tak|mampu ke|sempat tak|ok tak|okay tak|boleh tak|boleh ke|jadi tak|"
                  r"can i afford|can i make it|will it be enough|is it enough|enough money|afford it|survive|cukup duit|sustain)\b", re.I)
_NUM = re.compile(r"(?:rm\s*)?(\d[\d,]*(?:\.\d+)?)\s*(k|ribu|rb)?\b(?!\s*(?:hari|minggu|bulan|orang|kali|days?|weeks?|months?|people|friends?|kawan|%|peratus))", re.I)
_TOTAL_CUE = re.compile(r"(?:total|ada|only|just|cuma|hanya|bajet|budget|duit|have|got)\W+(?:\w+\W+){0,3}$", re.I)
_TOTAL_AFTER = re.compile(r"^\s*(?:je|saja|sahaja|only|total|jer)\b", re.I)
WEEKS = 14


def plan_check(text):
    """Detect an affordability question with loose numbers. Returns {'cost','total'(or None),'sem'} or None."""
    if not _CUE.search(text):
        return None
    nums = []
    for m in _NUM.finditer(text):
        v = float(m.group(1).replace(",", ""))
        if m.group(2):
            v *= 1000
        if v >= 5:
            nums.append((v, m.start(), m.end()))
    if not nums:
        return None
    sem = bool(re.search(r"\b(?:sem|semester|semester ini|this sem|term)\b", text, re.I))
    if len(nums) == 1:
        return {"cost": nums[0][0], "total": None, "sem": sem}
    total = None
    for v, st, en in nums:
        if _TOTAL_CUE.search(text[:st]) or _TOTAL_AFTER.search(text[en:]):
            total = v
    if total is None:
        total = max(n[0] for n in nums)
    cost = min((n[0] for n in nums if n[0] != total), default=None)
    return {"cost": cost, "total": total, "sem": sem} if cost else None


def plan_reply(p, style):
    cost, total = p["cost"], p["total"]
    left = total - cost
    pct = cost / total * 100
    wk, day = left / WEEKS, left / (WEEKS * 7)
    soft = max(50, int(round(total * 0.15 / 50.0) * 50))
    if cost >= total:
        head = _pick(style, "Not realistic: that is the whole amount, nothing left for food and transport.",
                     "Tak realistik: itu semua duit awak, tiada baki untuk makan dan pengangkutan.",
                     "Tak realistik la: tu dah habis semua duit kau, takde baki untuk makan & transport.")
        verdict = "no"
    elif pct > 30:
        head = _pick(style, f"Risky: RM{cost:,.0f} is {pct:.0f}% of your RM{total:,.0f}.", f"Berisiko: RM{cost:,.0f} ialah {pct:.0f}% daripada RM{total:,.0f} awak.",
                     f"Risky tu: RM{cost:,.0f} dah {pct:.0f}% daripada RM{total:,.0f} kau.")
        verdict = "risky"
    elif pct > 15:
        head = _pick(style, f"Possible but tight: RM{cost:,.0f} is {pct:.0f}% of your RM{total:,.0f}.", f"Boleh tapi ketat: RM{cost:,.0f} ialah {pct:.0f}% daripada RM{total:,.0f} awak.",
                     f"Boleh lepas, tapi ketat: RM{cost:,.0f} tu {pct:.0f}% daripada RM{total:,.0f} kau.")
        verdict = "tight"
    else:
        head = _pick(style, f"Yes, that looks fine: RM{cost:,.0f} is only {pct:.0f}% of your RM{total:,.0f}.", f"Ya, nampak okay: RM{cost:,.0f} cuma {pct:.0f}% daripada RM{total:,.0f} awak.",
                     f"Okay je: RM{cost:,.0f} cuma {pct:.0f}% daripada RM{total:,.0f} kau.")
        verdict = "ok"
    out = [head]
    if left > 0:
        out.append(_pick(style, f"After that you'd have RM{left:,.0f}, about RM{wk:,.0f}/week (RM{day:,.0f}/day) if the semester is {WEEKS} weeks.",
                         f"Selepas itu tinggal RM{left:,.0f}, lebih kurang RM{wk:,.0f}/minggu (RM{day:,.0f}/hari) kalau semester {WEEKS} minggu.",
                         f"Lepas tu tinggal RM{left:,.0f}, around RM{wk:,.0f}/minggu (RM{day:,.0f}/hari) kalau sem {WEEKS} minggu."))
    if verdict in ("tight", "risky", "no"):
        out.append(_pick(style, f"To stay safe: aim for about RM{soft:,.0f}, share the cost with friends, or save over a few weeks and go after exams. Keep rent, food and transport untouched.",
                         f"Supaya selamat: sasarkan sekitar RM{soft:,.0f}, kongsi kos dengan kawan, atau kumpul beberapa minggu dan pergi lepas peperiksaan. Jangan usik duit sewa, makan dan pengangkutan.",
                         f"Supaya selamat: target around RM{soft:,.0f}, share cost dengan kawan, atau kumpul few weeks & pergi lepas exam. Jangan usik duit sewa, makan, transport."))
    out.append(_pick(style, "(Assumption: 14-week semester. Tell me if yours is different.)", "(Andaian: semester 14 minggu. Bagitahu kalau lain.)", "(Andaian: sem 14 minggu. Bagitahu kalau lain ya.)"))
    return "\n".join(out), verdict, ["set had belanja", "split bill", "tips jimat"]


# ------------------------------------------------------------------ hypotheticals: "nak beli ... apa pendapat", "kena simpan berapa"
import difflib  # noqa: E402
from datetime import date  # noqa: E402

_PAST = re.compile(r"\b(?:tadi|semalam|kelmarin|yesterday|last night|just now|baru je|baru|dah|telah|paid|spent|bought|ago|catat|record|log|add)\b", re.I)
_FUTURE = re.compile(r"\b(?:nak|hendak|nanti|akan|plan|rancang|ingat nak|want to|wanna|going to|gonna|thinking of|should i|patut|kalau|jika|sekiranya|if i|apa pendapat|pendapat|worth|ok tak|sesuai tak|what do you think|what should)\b", re.I)
_BUY = re.compile(r"\b(?:nak|hendak|ingat nak|plan nak|want to|wanna|thinking of|thinking about|going to|nak cuba)\s+(?:\w+\s+)?(?:beli|buy|get|ambil|tempah|book|bayar|upgrade)\b|\b(?:nanti|later)\b.*\b(?:beli|buy)\b", re.I)
_OPINION = re.compile(r"\b(?:pendapat|opinion|worth|patut tak|patut ke|ok tak|ok ke|okay tak|sesuai|what do you think|should i|boleh tak|boleh ke|mahal ke|mahal tak|berbaloi)\b", re.I)
_SAVEQ = re.compile(r"\b(?:simpan|save|saving|savings|kumpul)\b", re.I)
_HOWMUCH = re.compile(r"\b(?:berapa|brp|how much|how many|patut|kena|perlu|need to)\b", re.I)
MONTHS = {"januari": 1, "january": 1, "februari": 2, "february": 2, "mac": 3, "march": 3, "april": 4, "mei": 5, "may": 5, "jun": 6, "june": 6, "julai": 7, "july": 7,
          "ogos": 8, "august": 8, "september": 9, "oktober": 10, "october": 10, "november": 11, "disember": 12, "december": 12, "dis": 12, "dec": 12, "jan": 1, "feb": 2,
          "mar": 3, "apr": 4, "jul": 7, "aug": 8, "sep": 9, "okt": 10, "oct": 10, "nov": 11}
_NEXTYEAR = re.compile(r"\b(?:tahun hadapan|tahun depan|next year|tahun akan datang)\b", re.I)
_INCOME_Q = re.compile(r"\b(?:bulanan|monthly|elaun|allowance|pendapatan|income|gaji|salary|duit bulan)\s*(?:aku|saya|i|kita)?\s*(?:rm|myr)?\s*(\d[\d,]*)", re.I)
_MONEY_TOPIC = re.compile(r"\b(?:duit|wang|money|belanja|spend|spending|simpan|save|saving|bajet|budget|elaun|allowance|jimat|boros|kewangan|finance|financial|gaji|hutang|loan|invest|pelaburan)\b", re.I)


def is_hypothetical(text):
    """A question / plan / condition, not a record of something that already happened."""
    if _PAST.search(text):
        return False
    return bool(_FUTURE.search(text) or "?" in text or (_HOWMUCH.search(text) and _SAVEQ.search(text)))


def future_purchase(text):
    """'nak beli makeup nanti tapi mahal rm400, apa pendapat awak' -> {'cost': 400.0 or None, 'opinion': True}."""
    if _PAST.search(text) or not (_BUY.search(text) or _WANT_AMT.search(text) or (_OPINION.search(text) and _FUTURE.search(text))):
        return None
    if _SAVEQ.search(text) and _HOWMUCH.search(text):
        return None
    from app.nlu import entities
    return {"cost": entities.parse_amount(text), "opinion": bool(_OPINION.search(text))}


def _month_token(w):
    w = w.lower()
    if w in MONTHS:
        return MONTHS[w]
    if len(w) >= 3:
        m = difflib.get_close_matches(w, [k for k in MONTHS if len(k) >= 4], n=1, cutoff=0.8)
        if m:
            return MONTHS[m[0]]
    return None


def months_until(text, today):
    """Whole months from today until the month named in the text ('bulan februaray tahun hadapan'); None if no month found."""
    target = None
    for w in re.findall(r"[A-Za-z]{3,}", text):
        m = _month_token(w)
        if m:
            target = m
            break
    nm = re.search(r"(\d+)\s*(?:bulan|months?)\b(?!\s*(?:ni|ini))", text, re.I)
    if target is None and nm:
        return max(int(nm.group(1)), 1), None
    if target is None:
        return None
    year = today.year + (1 if _NEXTYEAR.search(text) and target <= today.month else 0)
    if target < today.month or (target == today.month and not _NEXTYEAR.search(text)):
        year = today.year + 1
    elif _NEXTYEAR.search(text):
        year = today.year + 1
    months = (year * 12 + target) - (today.year * 12 + today.month)
    return max(months, 1), date(year, target, 1)


def savings_question(text, today):
    """'kena simpan rm berapa untuk travel februari' / 'kalau bulanan 500, simpan berapa' -> dict or None."""
    if not (_SAVEQ.search(text) and _HOWMUCH.search(text)):
        return None
    if _PAST.search(text):
        return None
    inc = _INCOME_Q.search(text)
    mu = months_until(text, today)
    from app.nlu import entities
    return {"income": float(inc.group(1).replace(",", "")) if inc else None, "months": mu[0] if mu else None, "target": mu[1] if mu else None,
            "cost": None if inc else entities.parse_amount(text), "topic": "trip" if re.search(r"\b(?:travel|trip|holiday|cuti|bercuti|jalan)\b", text, re.I) else None}


def money_topic(text):
    return bool(_MONEY_TOPIC.search(text))


def _m(n):
    return f"RM{n:,.0f}"


def savings_reply(q, style, allowance=None):
    inc = q["income"] or allowance
    out = []
    months, tgt = q["months"], q["target"]
    when = f" ({tgt.strftime('%b %Y')})" if tgt else ""
    if months and not q["cost"]:
        out.append(_pick(style, f"You have about {months} month(s) left{when}, roughly {months * 4} weeks. The formula is: trip cost ÷ {months}.",
                         f"Awak ada lebih kurang {months} bulan lagi{when}, kira-kira {months * 4} minggu. Formulanya: kos trip ÷ {months}.",
                         f"Kau ada around {months} bulan lagi{when}, kira-kira {months * 4} minggu. Formula dia: kos trip ÷ {months}."))
        ex = [800, 1500, 3000]
        out.append(_pick(style, "Examples: " + ", ".join(f"{_m(c)} trip → {_m(c / months)}/month" for c in ex) + ".",
                         "Contoh: " + ", ".join(f"trip {_m(c)} → {_m(c / months)}/bulan" for c in ex) + ".",
                         "Contoh: " + ", ".join(f"trip {_m(c)} → {_m(c / months)}/bulan" for c in ex) + "."))
    elif q["cost"] and months:
        out.append(_pick(style, f"To reach {_m(q['cost'])} in {months} month(s), save about {_m(q['cost'] / months)} a month ({_m(q['cost'] / months / 4.3)}/week).",
                         f"Untuk capai {_m(q['cost'])} dalam {months} bulan, simpan kira-kira {_m(q['cost'] / months)} sebulan ({_m(q['cost'] / months / 4.3)}/minggu).",
                         f"Nak capai {_m(q['cost'])} dalam {months} bulan, simpan around {_m(q['cost'] / months)} sebulan ({_m(q['cost'] / months / 4.3)}/minggu)."))
    if inc:
        lo, hi = inc * 0.1, inc * 0.2
        tail = ""
        if months:
            tail_en, tail_bm = f" Over {months} month(s) that is {_m(lo * months)} to {_m(hi * months)}.", f" Dalam {months} bulan itu {_m(lo * months)} hingga {_m(hi * months)}."
        else:
            tail_en = tail_bm = ""
        out.append(_pick(style, f"With RM{inc:,.0f} a month, a healthy target is 10 to 20%: {_m(lo)} to {_m(hi)} a month.{tail_en} If money is tight, start at 5% ({_m(inc * 0.05)}) and raise it slowly.",
                         f"Dengan RM{inc:,.0f} sebulan, sasaran sihat ialah 10 hingga 20%: {_m(lo)} hingga {_m(hi)} sebulan.{tail_bm} Kalau ketat, mula 5% ({_m(inc * 0.05)}) dan naikkan perlahan-lahan.",
                         f"Dengan RM{inc:,.0f} sebulan, target sihat 10 hingga 20%: {_m(lo)} hingga {_m(hi)} sebulan.{tail_bm} Kalau ketat, start 5% ({_m(inc * 0.05)}) lepas tu naik pelan-pelan."))
    else:
        out.append(_pick(style, "Tell me your monthly allowance and I'll work out a realistic amount (10 to 20% is the usual guide).",
                         "Bagitahu elaun bulanan awak dan saya kira jumlah yang realistik (10 hingga 20% ialah panduan biasa).",
                         "Bagitahu elaun bulanan kau, nanti aku kira jumlah yang realistik (10 hingga 20% panduan biasa)."))
    if q["topic"] and not q["cost"]:
        out.append(_pick(style, "What's the rough trip cost? Tell me and I'll give an exact monthly figure.", "Anggaran kos trip berapa? Bagitahu dan saya kira jumlah bulanan yang tepat.", "Anggaran kos trip berapa? Bagitahu, nanti aku kira jumlah bulanan yang tepat."))
    return "\n".join(out), ["nak simpan rm1500 untuk trip", "tips jimat"]


def purchase_reply(cost, f, style, afford=None):
    """Friendly opinion on a planned purchase, from the real ledger figures when we have them."""
    if cost is None:
        return (_pick(style, "Ooh, nice! How much is it? Tell me the price and I'll check it against your balance.",
                      "Boleh je! Berapa harganya? Bagitahu, saya semak dengan baki awak.",
                      "Boleh je! Berapa harga dia? Bagitahu, nanti aku check dengan baki kau."), [])
    out, ask = [], True
    if f and f.get("balance", 0) > 0 and afford:
        pct = cost / f["balance"] * 100
        v = afford["verdict"]
        if v == "yes":
            ask = False
            out.append(_pick(style, f"Go for it! {_m(cost)} is only {pct:.0f}% of your {_m(f['balance'])}, and you still stay within today's safe limit. You deserve it 😊",
                             f"Beli je! {_m(cost)} cuma {pct:.0f}% daripada baki {_m(f['balance'])} awak, dan masih dalam had selamat hari ni. Awak layak 😊",
                             f"Beli je lah! {_m(cost)} tu {pct:.0f}% je daripada baki {_m(f['balance'])} kau, masih dalam had selamat hari ni. Kau layak 😊"))
            out.append(_pick(style, "Tell me after you buy it and I'll log it for you.", "Lepas beli bagitahu saya, nanti saya catatkan.", "Lepas beli bagitahu aku, nanti aku catat."))
        elif v == "no":
            if afford["balance_after"] < 0:
                short = -afford["balance_after"]
                out.append(_pick(style, f"Hmm, I'd wait on this one. {_m(cost)} is more than the {_m(f['balance'])} you have now. You'd be {_m(short)} short.",
                                 f"Hmm, saya cadang tunggu dulu. {_m(cost)} lebih daripada baki {_m(f['balance'])} awak sekarang. Awak kurang {_m(short)}.",
                                 f"Hmm, aku cadang tunggu dulu. {_m(cost)} lebih daripada baki {_m(f['balance'])} kau sekarang. Kau kurang {_m(short)}."))
            else:
                out.append(_pick(style, f"Hmm, I'd wait on this one. {_m(cost)} is {pct:.0f}% of your {_m(f['balance'])}, so you'd have only {_m(afford['balance_after'])} left for {afford['days_remaining']} days. That would be really tight.",
                                 f"Hmm, saya cadang tunggu dulu. {_m(cost)} ialah {pct:.0f}% daripada baki {_m(f['balance'])} awak, tinggal {_m(afford['balance_after'])} je untuk {afford['days_remaining']} hari. Memang ketat.",
                                 f"Hmm, aku cadang tahan dulu. {_m(cost)} tu {pct:.0f}% daripada baki {_m(f['balance'])} kau, tinggal {_m(afford['balance_after'])} je untuk {afford['days_remaining']} hari. Ketat gila tu."))
        else:
            out.append(_pick(style, f"You can afford {_m(cost)}, but it's {pct:.0f}% of your balance. After that you can only spend about {_m(afford['new_safe_daily_limit'])} a day for {afford['days_remaining']} days. Still want it?",
                             f"Awak mampu beli ({_m(cost)}), tapi ia {pct:.0f}% daripada baki. Lepas tu awak boleh belanja sekitar {_m(afford['new_safe_daily_limit'])} sehari je untuk {afford['days_remaining']} hari. Masih nak?",
                             f"Kau mampu beli ({_m(cost)}), tapi tu {pct:.0f}% daripada baki kau. Lepas tu boleh spend around {_m(afford['new_safe_daily_limit'])} sehari je untuk {afford['days_remaining']} hari. Masih nak ke?"))
        if v != "yes":
            wk = 4 if cost <= 500 else 8 if cost <= 1500 else 12
            out.append(_pick(style, f"My tip: wait 2 or 3 days. If you still want it, save about {_m(cost / wk)} a week for {wk} weeks. Or look for a similar one near {_m(cost * 0.6)}.",
                             f"Tips saya: tunggu 2 atau 3 hari. Kalau masih nak, simpan sekitar {_m(cost / wk)} seminggu selama {wk} minggu. Atau cari yang serupa dalam {_m(cost * 0.6)}.",
                             f"Tips aku: tunggu 2-3 hari. Kalau masih nak, simpan around {_m(cost / wk)} seminggu {wk} minggu. Atau cari yang similar dalam {_m(cost * 0.6)}."))
    else:
        out.append(_pick(style, f"I can't see your balance yet, so here's a rule of thumb: keep wants under 15% of your monthly allowance. For {_m(cost)}, that means an allowance of about {_m(cost / 0.15)}.",
                         f"Saya belum nampak baki awak, jadi ini panduan: barang kehendak bawah 15% elaun bulanan. Untuk {_m(cost)}, elaun sekitar {_m(cost / 0.15)} sesuai.",
                         f"Aku belum nampak baki kau, jadi panduan: barang kehendak bawah 15% elaun bulanan. Untuk {_m(cost)}, elaun around {_m(cost / 0.15)} sesuai."))
    if ask:
        out.append(_pick(style, "Want me to set it as a savings goal?", "Nak saya tetapkan sebagai matlamat simpanan?", "Nak aku set jadi savings goal?"))
    return "\n".join(out), [f"nak simpan rm{cost:.0f} untuk beli ni", "baki berapa?"]
