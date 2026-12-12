"""Deterministic keyword routes for common read-only questions (balance, safe daily, summary, history, forecast, aid).
They run before the statistical model so that slang, typos and word order never turn a plain question into a
confirm prompt or a wrong action. Every route is read-only, so a wrong match can never change the ledger."""
import re

from app.nlu import advice_text

_SPEND_VERB = re.compile(r"\b(spent|paid|bought|beli|bayar|belanja rm|topup|top up|received|dapat|got paid|gaji|transfer)\b")
_AMT = re.compile(r"\d")

RULES = [
    ("junk", re.compile(r"^\W*\d+\W*$|<\s*script|\bor\s+1\s*=\s*1\b|\bdrop\s+table\b|--\s*$|;\s*select\b", re.I)),
    ("safe_daily", re.compile(r"\b(how much|berapa|brapa)\b.*\b(can i|boleh|patut|should)?\b.*\b(spend|belanja|guna)\b.*\b(today|hari ni|harini|hari ini|a day|per day|sehari|daily)\b"
                              r"|\b(sehari|setiap hari|per day|a day)\b.*\b(boleh|can)\b.*\b(spend|belanja)\b|\bsehari\b.*\b(spend|belanja)\b.*\b(brapa|berapa)\b"
                              r"|\bhad belanja harian\b|\bsafe daily\b|\bdaily (limit|budget)\b|\bburn rate\b")),
    ("forecast", re.compile(r"\b(ramalan|forecast|predict|ramal)\b|\b(will|should) my (money|balance|cash).*\blast\b|\bduit (cukup|sampai).*\b(hujung|elaun|gaji|bulan)\b"
                            r"|\bcukup (tak|ke).*\b(sampai|hingga)\b|\blast until\b|\bsampai (hujung bulan|elaun|gaji)\b")),
    ("history", re.compile(r"\b(last|latest|recent|terakhir|terbaru|senarai|list)\b.*\b(transactions?|transaksi|belanja|expenses?|spending)\b|\b(transactions?|transaksi)\b.*\b(last|terakhir|semalam|yesterday)\b|^\W*(history|sejarah|transaksi)\W*$")),
    ("summary", re.compile(r"\b(ringkasan|summary|rumusan|breakdown)\b|\bberapa\b.*\b(habis|belanja|spend)\b.*\b(utk|untuk|for|on|kat)\b|\bhow much (did|have) i (spend|spent)\b|\bspending\b")),
    ("aid_help", re.compile(r"\b(bantuan|aid|financial help|zakat|tabung|bursary|mohon bantuan)\b")),
    ("check_balance", re.compile(r"^\W*(balans|balance|baki|bal)(\s+(pls|plz|please|la|lah|je|jer|eh|ek|ya|dulu|dlu|sis|bro))*\W*$|\b(masih ada|ada lagi|tinggal|berapa lagi|lagi berapa)\b.*\b(duit|wang|money)\b|\bduit\b.*\b(tinggal|abis|habis|ada lagi|masih ada)\b.*\b(brapa|berapa|ke|tak|belom|belum)\b|\b(my|aku|saya)\b.*\bbalance\b|\bbaki\b.*\b(brapa|berapa|skrg|sekarang)\b|\bhow much (money )?(do i have|is left)\b|\bwassup money\b")),
    ("monthly_advice", re.compile(r"\b(risau|worried|worry|takut)\b.*\b(duit|money|cukup)\b")),
]


_SAVE_PROJ = re.compile(r"\b(simpan|save|saving|menabung)\b.*\b(sebulan|a month|per month|monthly|setiap bulan|seminggu|a week|per week|weekly)\b.*\b(dapat|get|how much|berapa|brapa|after|jadi|end up|total)\b")


_FAQ_Q = re.compile(r"^(what is|what are|what's|apa itu|apa tu|apakah|explain|terangkan)\b")
_WHATIF = re.compile(r"\b(skip|stop|cut|reduce|kurang(?:kan)?|berhenti|tak payah|xpayah)\b.*\b\d+\s*(?:x|times|kali|kl)\b.*\b(week|weekly|seminggu|sminggu|minggu|mggu)\b")
_UNDO = re.compile(r"\b(undo|padam|buang|batalkan)\b.*\b(tadi|last|terakhir|salah)\b|\b(undo|batalkan) (la |lah )?(tadi|last|terakhir)\b|^\W*undo\W*$")
_BAD_AMT = re.compile(r"\b(?:rm|myr)\s*-\s*\d|-\s*\d+\s*(?:ringgit)\b")
_FOOD_Q = re.compile(r"\b(nak makan apa|makan apa|what to eat|nak makan mana|best .{2,30}(kat|dekat) mana|(kat|dekat) mana (best|sedap|murah)|where to eat|mana sedap)\b")
_SPLIT_Q = re.compile(r"\b(split|bahagi|bahagikan|bagi|share)\b.*\d.*\b(orang|org|friends?|kawan|kwn|people|pax|ppl|among|between|antara)\b|\b(split|bahagi)\b.*\b(among|between|antara)\s+\d")


def route(text: str):
    """Return an intent name or None. Messages that record spending/income or contain a question about an amount fall through."""
    t = re.sub(r"\s+", " ", text.lower()).strip()
    if not t:
        return None
    if _BAD_AMT.search(t):
        return "bad_amount"
    if _WHATIF.search(t) and not re.search(r"\b(rm|myr)\s*\d", t):
        return "what_if"
    if _UNDO.search(t):
        return "undo"
    if _FOOD_Q.search(t) and not _AMT.search(t):
        return "find_food"
    if re.search(r"\b(split|bahagi|bahagikan)\s+\d+\b", t) and re.search(r"\b(rm|myr)\s*\d", t):
        return "split_bill"
    if _SPLIT_Q.search(t) and re.search(r"\b(rm|myr)\s*\d|\d+\s*(rm|ringgit)\b", t):
        return "split_bill"
    if _FAQ_Q.search(t) and not _AMT.search(t) and not re.search(r"\b(my|aku|saya|baki|balance)\b", t):
        return "faq"
    if advice_text.is_off_topic(t):
        return None  # 'book summary' is not a spending summary; the intent gate sends it to out_of_scope
    if re.search(r"\b(how (?:to|do i|can i)|cara|macam mana nak|camna nak|cmne nk|how)\b.*\b(save|saving|jimat|simpan|menabung)\b", t) and not _AMT.search(t):
        return "advice"
    if _SAVE_PROJ.search(t) and _AMT.search(t):
        return "save_projection"
    if re.search(r"\b(advice|advise|nasihat|tips?|cadangan|suggest|review|analy[sz]e|assess|feedback|evaluate)\b", t):
        return None
    for name, rx in RULES:
        if rx.search(t):
            if name not in ("junk", "history") and _AMT.search(t):
                continue
            return name
    return None
