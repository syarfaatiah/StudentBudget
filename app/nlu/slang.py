"""Informal Malay / English / rojak normaliser (SMS-style spellings -> standard words).

Applied ONLY to the text the intent model sees; amounts, merchants and the saved description keep the user's
original words. Whole-token replacement, so nothing inside a word is touched."""
import re

SLANG = {
    # Malay shortenings
    "camtu": "macam tu", "cmtu": "macam tu", "camni": "macam ini", "cmni": "macam ini", "mcm": "macam", "cam": "macam",
    "camna": "macam mana", "cmna": "macam mana", "cmne": "macam mana", "mcmana": "macam mana",
    "xde": "tiada", "tkde": "tiada", "takde": "tiada", "xda": "tiada", "tiade": "tiada", "xnak": "tak nak", "taknak": "tak nak",
    "xboleh": "tak boleh", "takbole": "tak boleh", "xcukup": "tak cukup", "xmampu": "tak mampu",
    "sngt": "sangat", "sgt": "sangat", "dgn": "dengan", "dgnn": "dengan", "yg": "yang", "utk": "untuk", "untk": "untuk",
    "bkn": "bukan", "blh": "boleh", "bleh": "boleh", "bole": "boleh", "tp": "tapi", "tpi": "tapi", "sbb": "sebab", "sebb": "sebab",
    "kt": "kat", "jgk": "jugak", "jgak": "jugak", "lg": "lagi", "lgi": "lagi", "smpai": "sampai", "smpi": "sampai",
    "hbs": "habis", "habiss": "habis", "byk": "banyak", "bnyk": "banyak", "nk": "nak", "dh": "dah", "dh ": "dah",
    "tgk": "tengok", "mkn": "makan", "mkan": "makan", "mknn": "makan", "td": "tadi", "tdi": "tadi", "smlm": "semalam",
    "hr": "hari", "hri": "hari", "mggu": "minggu", "mngu": "minggu", "bln": "bulan", "pastu": "lepas tu", "lepastu": "lepas tu",
    "duid": "duit", "doit": "duit", "dwit": "duit", "dpt": "dapat", "dpat": "dapat", "bg": "bagi", "bgi": "bagi",
    "ckp": "cakap", "cakp": "cakap", "stgh": "setengah", "sme": "sama", "sma": "sama", "org": "orang", "ape": "apa", "pe": "apa",
    "kenape": "kenapa", "knp": "kenapa", "mne": "mana", "mana2": "mana mana", "bile": "bila", "brp": "berapa", "berape": "berapa",
    "jimatt": "jimat", "bjt": "bajet", "bajt": "bajet", "aq": "aku", "akuu": "aku", "ak": "aku", "ko": "kau", "korang": "kamu semua",
    "tk": "tak", "mmg": "memang", "mmang": "memang", "leh": "boleh", "gi": "pergi", "blnja": "belanja", "blanja": "belanja", "skrg": "sekarang", "skarg": "sekarang",
    # dialect words seen in real Manglish posts (Manglish NLP dataset, MIT): Kelantan/Terengganu/Sarawak/Penang
    "ambo": "aku", "kamek": "aku", "hang": "kau", "mung": "kau", "gilo": "gila", "gilak": "gila", "kitak": "kamu",
    "gaji": "gaji", "sem": "semester", "sempat": "sempat", "lps": "lepas", "lpas": "lepas",
    # English texting
    "fwend": "friend", "frens": "friends", "fren": "friend", "u": "you", "ur": "your", "pls": "please", "plz": "please", "plss": "please",
    "tmrw": "tomorrow", "tmr": "tomorrow", "bcs": "because", "bcz": "because", "thx": "thanks", "tq": "thanks", "wanna": "want to",
    "gonna": "going to", "gotta": "have to", "dunno": "do not know", "idk": "i do not know", "rn": "right now", "abt": "about",
    "ppl": "people", "msg": "message", "mny": "money", "bal": "balance",
    "wats": "what is", "whats": "what is", "wat": "what", "hw": "how", "hwmuch": "how much", "spnd": "spend", "spnt": "spent", "tdy": "today", "2day": "today",
    "blnc": "balance", "blnce": "balance", "txn": "transaction", "txns": "transactions", "trx": "transaction", "mth": "month", "tis": "this", "ths": "this",
    "exp": "expense", "inc": "income", "bki": "baki", "bakii": "baki", "bakie": "baki", "ringks": "ringkasan", "trnsaksi": "transaksi",
}
# domain vocabulary for typo repair: only long, money-specific words, so ordinary words are never rewritten
_VOCAB = ("balance", "transaction", "transactions", "summary", "spending", "expense", "expenses", "budget", "allowance", "savings", "limit",
          "income", "forecast", "afford", "advice", "belanja", "perbelanjaan", "simpanan", "bajet", "elaun", "ringkasan", "transaksi",
          "hutang", "berapa", "pendapatan", "jimat", "tabung", "today", "tomorrow", "yesterday")
import difflib  # noqa: E402
_TOK = re.compile(r"[A-Za-z']+")


def _repair(w: str) -> str:
    lw = w.lower()
    if len(lw) < 5 or lw in _VOCAB:
        return w
    m = difflib.get_close_matches(lw, _VOCAB, n=1, cutoff=0.84)
    return m[0] if m else w


def normalize(text: str) -> str:
    def sub(m):
        w = m.group(0)
        lw = w.lower()
        if lw in SLANG:
            return SLANG[lw]
        return _repair(w)
    t = _TOK.sub(sub, text)
    t = re.sub(r"([a-z])\1{2,}", r"\1\1", t, flags=re.I)   # 'sangaaat' -> 'sangaat'
    return re.sub(r"\s{2,}", " ", t).strip()
